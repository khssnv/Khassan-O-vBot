from collections.abc import Hashable, Iterator
from graphlib import CycleError, TopologicalSorter
from os import getenv
from pathlib import Path
from typing import Annotated

import yaml
from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict
from yaml.constructor import ConstructorError

GENERAL_TOPIC_ID = 1
CHANNEL_ID_OFFSET = 10**12
ChannelId = Annotated[int, Field(lt=-CHANNEL_ID_OFFSET)]
SourceIds = Annotated[list[ChannelId], Field(min_length=1)]
TopicId = Annotated[int, Field(ge=1, le=2**31 - 1)]
ChannelForwarding = dict[
    ChannelId, SourceIds | Annotated[dict[TopicId, SourceIds], Field(min_length=1)]
]


class ConfigurationError(ValueError):
    pass


class UniqueKeyLoader(yaml.SafeLoader):
    def construct_mapping(self, node, deep=False):
        self.flatten_mapping(node)
        mapping = {}
        for key_node, value_node in node.value:
            key = self.construct_object(key_node, deep=deep)
            if not isinstance(key, Hashable):
                raise ConstructorError(
                    None, None, "invalid mapping key", key_node.start_mark
                )
            if key in mapping:
                label = f" {key}" if type(key) is int else ""
                raise ConstructorError(
                    None, None, f"duplicate key{label}", key_node.start_mark
                )
            mapping[key] = self.construct_object(value_node, deep=deep)
        return mapping


class TelegramClientSettings(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    api_id: Annotated[int, Field(ge=1, le=2**31 - 1)]


def iter_destinations(
    routes: ChannelForwarding,
) -> Iterator[tuple[int, int | None, list[int]]]:
    for destination, sources_or_topics in routes.items():
        if isinstance(sources_or_topics, list):
            yield destination, None, sources_or_topics
        else:
            for topic, source_ids in sources_or_topics.items():
                yield destination, topic, source_ids


class Settings(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, hide_input_in_errors=True)

    me: int
    telegram_client: TelegramClientSettings
    channel_forwarding: ChannelForwarding

    @field_validator("channel_forwarding")
    @classmethod
    def validate_routes(cls, routes: ChannelForwarding) -> ChannelForwarding:
        graph = TopologicalSorter()
        for destination, topic, sources in iter_destinations(routes):
            seen = set()
            for source in sources:
                if source in seen:
                    label = (
                        f"{destination} (topic {topic})"
                        if topic is not None
                        else destination
                    )
                    raise ValueError(f"duplicate source in {source} -> {label}")
                seen.add(source)
            graph.add(destination, *sources)
        try:
            graph.prepare()
        except CycleError as error:
            cycle = " -> ".join(map(str, error.args[1]))
            raise ValueError(f"routing cycle: {cycle}") from error
        return routes


def load_settings() -> Settings:
    path = Path(getenv("CONFIG_FILE", "config.yaml"))
    try:
        with path.open(encoding="utf-8") as stream:
            data = yaml.load(stream, Loader=UniqueKeyLoader)
    except (OSError, UnicodeError) as error:
        raise ConfigurationError(f"Cannot read configuration {path}: {error}") from None
    except yaml.MarkedYAMLError as error:
        mark = error.problem_mark
        location = f"{path}:{mark.line + 1}:{mark.column + 1}" if mark else str(path)
        raise ConfigurationError(f"{location}: {error.problem}") from None
    except yaml.YAMLError:
        raise ConfigurationError(f"{path}: invalid YAML") from None
    try:
        return Settings.model_validate(data)
    except ValidationError as error:
        raise ConfigurationError(f"{path}: {error}") from None


class TelegramClientCredentials(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="TELEGRAM_CLIENT_",
        env_file=".env",
        dotenv_filtering="only_existing",
        hide_input_in_errors=True,
    )

    # TODO: Provide a way to generate an authorized Telethon StringSession for .env.
    string_session: Annotated[str, Field(min_length=1, repr=False)]
    api_hash: str


class TelegramBotCredentials(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="TELEGRAM_BOT_",
        env_file=".env",
        dotenv_filtering="only_existing",
        hide_input_in_errors=True,
    )

    token: str
