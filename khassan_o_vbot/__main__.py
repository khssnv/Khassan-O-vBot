import asyncio
import logging
import signal
from contextlib import ExitStack

from pydantic import ValidationError

from khassan_o_vbot import bot, client
from khassan_o_vbot.settings import (
    ConfigurationError,
    Settings,
    TelegramBotCredentials,
    TelegramClientCredentials,
    load_settings,
)
from khassan_o_vbot.shutdown import run_until_shutdown


def main() -> int:
    logging.basicConfig(level=logging.INFO)
    try:
        settings = load_settings()
        client_credentials = TelegramClientCredentials()
        bot_credentials = TelegramBotCredentials()
    except (ConfigurationError, ValidationError) as error:
        logging.error("%s", error)
        return 1

    return asyncio.run(serve(settings, client_credentials, bot_credentials))


async def serve(
    settings: Settings,
    client_credentials: TelegramClientCredentials,
    bot_credentials: TelegramBotCredentials,
) -> int:
    shutdown = asyncio.Event()
    loop = asyncio.get_running_loop()
    failed = False

    def request_shutdown(signum, frame):
        loop.call_soon_threadsafe(shutdown.set)

    async def run_worker(name, work):
        nonlocal failed
        try:
            await work
        except Exception:
            failed = True
            logging.exception("%s failed", name)
            shutdown.set()

    with ExitStack() as handlers:
        for signum in (signal.SIGINT, signal.SIGTERM):
            previous = signal.signal(signum, request_shutdown)
            handlers.callback(signal.signal, signum, previous)

        async with asyncio.TaskGroup() as tasks:
            tasks.create_task(
                run_worker(
                    "Telegram client",
                    run_until_shutdown(
                        client.forward_channel_posts(settings, client_credentials),
                        shutdown,
                    ),
                )
            )
            tasks.create_task(
                run_worker(
                    "Telegram bot",
                    bot.serve(settings.me, bot_credentials, shutdown=shutdown),
                )
            )

    return int(failed)


if __name__ == "__main__":
    raise SystemExit(main())
