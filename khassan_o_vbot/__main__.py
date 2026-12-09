import asyncio
import logging
import multiprocessing
from collections import defaultdict

from aiogram import Bot, Dispatcher, types
from aiogram.filters import Command
from pydantic import ValidationError
from telethon import TelegramClient, events

from khassan_o_vbot.utils.settings import (
    GENERAL_TOPIC_ID,
    ConfigurationError,
    Settings,
    TelegramBotCredentials,
    TelegramClientCredentials,
    iter_destinations,
    load_settings,
)


async def run_telethon(settings: Settings, credentials: TelegramClientCredentials):
    logging.info("Starting telegram client")

    client = TelegramClient(
        credentials.session,
        settings.telegram_client.api_id,
        credentials.api_hash,
        proxy=None,
    )

    routes: defaultdict[int, list[tuple[int, int | None]]] = defaultdict(list)
    for destination, topic, source_ids in iter_destinations(
        settings.channel_forwarding
    ):
        for source in source_ids:
            routes[source].append((destination, topic))
    sources = tuple(routes)

    dialog_load_lock = asyncio.Lock()
    dialogs_loaded = False

    async def resolve_destination(destination: int):
        nonlocal dialogs_loaded
        dialogs_already_loaded = dialogs_loaded
        try:
            return await client.get_input_entity(destination)
        except ValueError:
            if dialogs_already_loaded:
                raise
            async with dialog_load_lock:
                if not dialogs_loaded:
                    # Fetch access hashes for channels known to the account.
                    await client.get_dialogs()
                    dialogs_loaded = True
        return await client.get_input_entity(destination)

    # TODO: Preserve media groups when forwarding albums. Telegram can deliver
    # items far apart, so a fixed timeout can split a group. Telethon's Album
    # event can miss a lone item. Pending items must survive disconnects.
    # https://github.com/LonamiWebs/Telethon/issues/4075
    @client.on(events.NewMessage(chats=sources, incoming=True))
    async def forward_message(event):
        message = event.message
        source = event.chat_id
        for destination, topic in routes.get(source, ()):
            top_msg_id = topic if topic != GENERAL_TOPIC_ID else None
            try:
                target = await resolve_destination(destination)
                forwarded = await client.forward_messages(
                    target, message, top_msg_id=top_msg_id
                )
            except Exception:
                logging.exception(
                    "Forward failed: source=%s publication=%s destination=%s topic=%s",
                    source,
                    message.id,
                    destination,
                    topic,
                )
            else:
                if forwarded is None:
                    logging.error(
                        "Incomplete forward: source=%s publication=%s destination=%s "
                        "topic=%s",
                        source,
                        message.id,
                        destination,
                        topic,
                    )

    async with client:
        await client.run_until_disconnected()


def create_dispatcher(me: int) -> Dispatcher:
    dp = Dispatcher()

    @dp.startup()
    async def on_startup(bot: Bot):
        await bot.send_message(me, "Started.", disable_notification=True)

    @dp.shutdown()
    async def on_shutdown(bot: Bot):
        await bot.send_message(me, "Terminating...", disable_notification=True)

    async def has_text(message: types.Message) -> bool:
        return message.text is not None

    @dp.message(has_text, Command("me"))
    async def me_cmd(message: types.Message):
        logging.info(f"command me, {message.message_id=}, {message.from_user=}")
        await message.answer(message.text)

    @dp.message(has_text)
    async def handler(message: types.Message):
        logging.info(f"incoming message, {message.message_id=}, {message.from_user=}")
        await message.answer(message.text)

    return dp


async def run_aiogram(me: int, credentials: TelegramBotCredentials):
    logging.info("Starting telegram bot")
    dp = create_dispatcher(me)

    async with Bot(token=credentials.token) as bot:
        await bot.delete_webhook(drop_pending_updates=True)
        await dp.start_polling(bot, close_bot_session=False)


def telethon_main(settings: Settings, credentials: TelegramClientCredentials):
    logging.basicConfig(level=logging.INFO)
    asyncio.run(run_telethon(settings, credentials))


def aiogram_main(me: int, credentials: TelegramBotCredentials):
    logging.basicConfig(level=logging.INFO)
    asyncio.run(run_aiogram(me, credentials))


def main() -> int:
    logging.basicConfig(level=logging.INFO)
    try:
        settings = load_settings()
        client_credentials = TelegramClientCredentials()
        bot_credentials = TelegramBotCredentials()
    except (ConfigurationError, ValidationError) as error:
        logging.error("%s", error)
        return 1

    # TODO: Move worker targets to an importable module so spawn and forkserver
    # can resolve them when launched with python -m khassan_o_vbot. Propagate
    # worker failures through the parent's exit status.
    telethon_proc = multiprocessing.Process(
        target=telethon_main, args=(settings, client_credentials)
    )
    aiogram_proc = multiprocessing.Process(
        target=aiogram_main, args=(settings.me, bot_credentials)
    )
    telethon_proc.start()
    aiogram_proc.start()
    telethon_proc.join()
    aiogram_proc.join()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
