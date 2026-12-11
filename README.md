# Khassan-O-vBot

My digital assistant.

## Create a Telegram user session

Telegram client (Telethon) uses a saved session to connect as your Telegram user
account without asking you to sign in on each startup.

1. **Get your Telegram API credentials.** Sign in at <https://my.telegram.org/>
   and open API development tools at <https://my.telegram.org/apps>. Create an
   application if needed, then locate its `api_id` and `api_hash`. Telegram API
   instructions: <https://core.telegram.org/api/obtaining_api_id>.

1. **Run the session setup script.** In an interactive terminal with the project
   dependencies installed, run the module
   [`scripts.create_session`](scripts/create_session.py) from the project root.

   To enter your API ID at the prompt, run

   ```sh
   python -m scripts.create_session
   ```

   To pass your API ID as an argument, replace `123456` with your `api_id` and
   run

   ```sh
   python -m scripts.create_session --api-id 123456
   ```

   The script always prompts for `api_hash` with hidden input because it is a
   secret.

1. **Sign in to Telegram.** Enter your phone number and the login code Telegram
   sends you. If prompted, enter your two-step verification password.

1. **Configure the bot.** Set `TELEGRAM_CLIENT_API_HASH` and
   `TELEGRAM_CLIENT_STRING_SESSION` in the bot's environment or in its `.env`
   file. Use the session value from the script's output. Environment variables
   take precedence over `.env`. Keep the session private. It grants access to
   your Telegram account.
   [Telethon session documentation](https://docs.telethon.dev/en/stable/concepts/sessions.html#string-sessions)
