from pydantic_settings import BaseSettings, SettingsConfigDict


class TelegramClientCredentials(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="TELEGRAM_CLIENT_")

    session: str
    api_id: int
    api_hash: str


class TelegramBotCredentials(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="TELEGRAM_BOT_")

    token: str


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="TELEGRAM_")

    me: int
    aggregation_channel: int
    aggregated_chats: set[str]
    tgclient_creds: TelegramClientCredentials
    tgbot_creds: TelegramBotCredentials


settings = Settings(
    tgclient_creds=TelegramClientCredentials(), tgbot_creds=TelegramBotCredentials()
)
