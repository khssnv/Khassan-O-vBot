import logging
import multiprocessing

from pydantic import ValidationError

from khassan_o_vbot import bot, client
from khassan_o_vbot.settings import (
    ConfigurationError,
    TelegramBotCredentials,
    TelegramClientCredentials,
    load_settings,
)


def main() -> int:
    logging.basicConfig(level=logging.INFO)
    try:
        settings = load_settings()
        client_credentials = TelegramClientCredentials()
        bot_credentials = TelegramBotCredentials()
    except (ConfigurationError, ValidationError) as error:
        logging.error("%s", error)
        return 1

    # TODO: Propagate worker failures through the parent's exit status.
    client_process = multiprocessing.Process(
        target=client.run, args=(settings, client_credentials)
    )
    bot_process = multiprocessing.Process(
        target=bot.run, args=(settings.me, bot_credentials)
    )
    client_process.start()
    bot_process.start()
    client_process.join()
    bot_process.join()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
