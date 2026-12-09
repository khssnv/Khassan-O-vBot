import asyncio
import logging

from aiogram import Bot, Dispatcher, types
from aiogram.filters import Command

from khassan_o_vbot.settings import TelegramBotCredentials
from khassan_o_vbot.shutdown import run_until_shutdown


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
    async def echo_handler(message: types.Message):
        logging.info(f"incoming message, {message.message_id=}, {message.from_user=}")
        await message.answer(message.text)

    return dp


async def serve(
    me: int, credentials: TelegramBotCredentials, *, shutdown: asyncio.Event
):
    logging.info("Starting telegram bot")
    dp = create_dispatcher(me)

    async with Bot(token=credentials.token) as bot:
        await run_until_shutdown(
            bot.delete_webhook(drop_pending_updates=True), shutdown
        )
        await run_until_shutdown(
            dp.start_polling(bot, close_bot_session=False, handle_signals=False),
            shutdown,
            stop=dp.stop_polling,
        )
