import asyncio
import logging
import multiprocessing

from aiogram import Bot, Dispatcher, types
from aiogram.filters import Command
from telethon import TelegramClient, events

from khassan_o_vbot.utils.settings import settings

logging.basicConfig(level=logging.INFO)


async def run_telethon():
    logging.info("Starting telegram client")

    client = TelegramClient(
        settings.tgclient_creds.session,
        settings.tgclient_creds.api_id,
        settings.tgclient_creds.api_hash,
        proxy=None,
    )

    @client.on(events.NewMessage(chats=settings.aggregated_chats, incoming=True))
    async def handler(event):
        logging.info(event)
        await client.forward_messages(settings.aggregation_channel, event.message)

    async with client:
        await client.run_until_disconnected()


async def run_aiogram():
    logging.info("Starting telegram bot")

    dp = Dispatcher()

    @dp.startup()
    async def on_startup(bot: Bot):
        await bot.send_message(settings.me, "Started.", disable_notification=True)

    @dp.shutdown()
    async def on_shutdown(bot: Bot):
        await bot.send_message(settings.me, "Terminating...", disable_notification=True)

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

    async with Bot(token=settings.tgbot_creds.token) as bot:
        await bot.delete_webhook(drop_pending_updates=True)
        await dp.start_polling(bot, close_bot_session=False)


def telethon_main():
    asyncio.run(run_telethon())


def aiogram_main():
    asyncio.run(run_aiogram())


if __name__ == "__main__":
    telethon_proc = multiprocessing.Process(target=telethon_main)
    aiogram_proc = multiprocessing.Process(target=aiogram_main)
    telethon_proc.start()
    aiogram_proc.start()
    telethon_proc.join()
    aiogram_proc.join()
