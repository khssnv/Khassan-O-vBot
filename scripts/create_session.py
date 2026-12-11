from argparse import ArgumentParser
from contextlib import redirect_stdout
from getpass import GetPassWarning, getpass
from sys import stderr
from warnings import catch_warnings

from telethon.sessions import StringSession
from telethon.sync import TelegramClient


def main() -> None:
    parser = ArgumentParser(
        description="Print a Telegram user session for Khassan-O-vBot."
    )
    parser.add_argument(
        "--api-id", type=int, help="Telegram API ID (prompted if omitted)"
    )
    args = parser.parse_args()

    with redirect_stdout(stderr):
        api_id = args.api_id
        if api_id is None:
            try:
                api_id = int(input("Telegram API ID: "))
            except ValueError:
                raise SystemExit("Telegram API ID must be an integer.") from None
        if not 1 <= api_id <= 2**31 - 1:
            raise SystemExit("Telegram API ID must be between 1 and 2147483647.")

        try:
            with catch_warnings(action="error", category=GetPassWarning):
                api_hash = getpass("Telegram API hash: ").strip()
        except GetPassWarning:
            raise SystemExit("Use a terminal that supports hidden input.") from None
        if not api_hash:
            raise SystemExit("Telegram API hash is required.")

        with TelegramClient(StringSession(), api_id, api_hash) as client:
            user = client.get_me()
            if user is None or user.bot:
                raise SystemExit("Sign in with a Telegram user account.")
            session = client.session.save()

    print(f"export TELEGRAM_CLIENT_STRING_SESSION={session}")


if __name__ == "__main__":
    main()
