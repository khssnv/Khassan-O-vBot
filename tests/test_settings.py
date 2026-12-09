import os
import subprocess
import sys
from pathlib import Path

import pytest
from pydantic import ValidationError

from khassan_o_vbot import __main__ as app
from khassan_o_vbot import bot, client
from khassan_o_vbot.settings import (
    ConfigurationError,
    Settings,
    TelegramBotCredentials,
    TelegramClientCredentials,
    load_settings,
)

PROJECT_ROOT = Path(__file__).resolve().parents[1]
CHANNEL_A = -1000000000001
CHANNEL_B = -1000000000002
CHANNEL_C = -1000000000003
CHANNEL_D = -1000000000004
CONFIG = """\
me: 123456789
telegram_client:
  api_id: 12345
channel_forwarding:
  -1000000000003: [-1000000000001]
  -1000000000004: [-1000000000001, -1000000000002]
"""
ROUTES = {
    CHANNEL_C: [CHANNEL_A],
    CHANNEL_D: [CHANNEL_A, CHANNEL_B],
}


def validate_routes(routes):
    return Settings.model_validate({
        "me": 123456789,
        "telegram_client": {"api_id": 12345},
        "channel_forwarding": routes,
    })


def route_errors(routes):
    with pytest.raises(ValidationError) as raised:
        validate_routes(routes)
    return raised.value.errors()


def test_one_source_can_feed_multiple_topics_of_a_supergroup():
    routes = {
        CHANNEL_C: [CHANNEL_A],
        CHANNEL_D: {1: [CHANNEL_A], 42: [CHANNEL_A]},
    }
    assert validate_routes(routes).channel_forwarding == routes


@pytest.mark.parametrize(
    ("routes", "error_type", "location"),
    [
        pytest.param(None, "dict_type", (), id="null-map"),
        pytest.param([1, 2], "dict_type", (), id="list-instead-of-map"),
        pytest.param(
            {"destination": [CHANNEL_B]},
            "int_type",
            ("destination", "[key]"),
            id="named-channel",
        ),
        pytest.param(
            {str(CHANNEL_A): [CHANNEL_B]},
            "int_type",
            (str(CHANNEL_A), "[key]"),
            id="quoted-channel",
        ),
        pytest.param(
            {CHANNEL_A: CHANNEL_B}, "list_type", (CHANNEL_A,), id="scalar-source"
        ),
        pytest.param(
            {CHANNEL_A: [str(CHANNEL_B)]}, "int_type", (CHANNEL_A,), id="quoted-source"
        ),
        pytest.param(
            {CHANNEL_A: [True]}, "int_type", (CHANNEL_A,), id="boolean-source"
        ),
        pytest.param(
            {CHANNEL_A: [2.5]}, "int_type", (CHANNEL_A,), id="fractional-source"
        ),
        pytest.param(
            {CHANNEL_A: []}, "too_short", (CHANNEL_A,), id="empty-channel-route"
        ),
        pytest.param({CHANNEL_A: {}}, "too_short", (CHANNEL_A,), id="empty-topic-map"),
        pytest.param(
            {CHANNEL_A: {42: []}}, "too_short", (CHANNEL_A,), id="empty-topic-route"
        ),
        pytest.param(
            {CHANNEL_A: {42: [False]}},
            "int_type",
            (CHANNEL_A,),
            id="boolean-topic-source",
        ),
    ],
)
def test_invalid_route_structure(routes, error_type, location):
    prefix = ("channel_forwarding", *location)
    assert error_type in {
        error["type"]
        for error in route_errors(routes)
        if error["loc"][: len(prefix)] == prefix
    }


@pytest.mark.parametrize(
    ("routes", "destination", "location_suffix"),
    [
        pytest.param({42: [CHANNEL_A]}, 42, ("[key]",), id="positive-destination"),
        pytest.param({-42: [CHANNEL_A]}, -42, ("[key]",), id="non-channel-destination"),
        pytest.param({CHANNEL_A: [42]}, CHANNEL_A, (0,), id="positive-source"),
        pytest.param(
            {CHANNEL_A: {1: [-42]}}, CHANNEL_A, (1, 0), id="non-channel-source"
        ),
        pytest.param(
            {CHANNEL_A: [-1000000000000]}, CHANNEL_A, (0,), id="zero-channel-id"
        ),
    ],
)
def test_forwarding_requires_marked_channel_ids(routes, destination, location_suffix):
    suffix_start = -len(location_suffix)
    assert any(
        error["type"] == "less_than"
        and error["loc"][:2] == ("channel_forwarding", destination)
        and error["loc"][suffix_start:] == location_suffix
        for error in route_errors(routes)
    )


@pytest.mark.parametrize(
    ("topic_id", "error_type"),
    [
        pytest.param("42", "int_type", id="quoted"),
        pytest.param(True, "int_type", id="boolean"),
        pytest.param(0, "greater_than_equal", id="zero"),
        pytest.param(-1, "greater_than_equal", id="negative"),
        pytest.param(2**31, "less_than_equal", id="too-large"),
    ],
)
def test_invalid_topic_id(topic_id, error_type):
    assert error_type in {
        error["type"]
        for error in route_errors({CHANNEL_A: {topic_id: [CHANNEL_B]}})
        if error["loc"][:2] == ("channel_forwarding", CHANNEL_A)
        and error["loc"][-1] == "[key]"
    }


@pytest.mark.parametrize(
    ("routes", "message"),
    [
        pytest.param(
            {CHANNEL_A: [CHANNEL_B, CHANNEL_B]},
            f"duplicate source in {CHANNEL_B} -> {CHANNEL_A}",
            id="channel",
        ),
        pytest.param(
            {CHANNEL_A: {42: [CHANNEL_B, CHANNEL_B]}},
            f"duplicate source in {CHANNEL_B} -> {CHANNEL_A} (topic 42)",
            id="topic",
        ),
    ],
)
def test_duplicate_source_in_route(routes, message):
    (error,) = route_errors(routes)
    assert error["loc"] == ("channel_forwarding",)
    assert error["type"] == "value_error"
    assert str(error["ctx"]["error"]) == message


@pytest.mark.parametrize(
    ("routes", "edges"),
    [
        pytest.param(
            {CHANNEL_A: [CHANNEL_A]}, {(CHANNEL_A, CHANNEL_A)}, id="channel-self-loop"
        ),
        pytest.param(
            {CHANNEL_A: {42: [CHANNEL_A]}},
            {(CHANNEL_A, CHANNEL_A)},
            id="topic-self-loop",
        ),
        pytest.param(
            {CHANNEL_A: [CHANNEL_C], CHANNEL_B: [CHANNEL_A], CHANNEL_C: [CHANNEL_B]},
            {(CHANNEL_A, CHANNEL_B), (CHANNEL_B, CHANNEL_C), (CHANNEL_C, CHANNEL_A)},
            id="channels",
        ),
        pytest.param(
            {CHANNEL_A: {42: [CHANNEL_B]}, CHANNEL_B: [CHANNEL_A]},
            {(CHANNEL_A, CHANNEL_B), (CHANNEL_B, CHANNEL_A)},
            id="mixed",
        ),
    ],
)
def test_routing_cycle_reports_edges_in_route_order(routes, edges):
    (error,) = route_errors(routes)
    assert error["loc"] == ("channel_forwarding",)
    assert error["type"] == "value_error"
    label, _, chain = str(error["ctx"]["error"]).partition(": ")
    assert label == "routing cycle"
    ids = [int(channel_id) for channel_id in chain.split(" -> ")]
    assert ids[0] == ids[-1]
    assert set(zip(ids, ids[1:])) == edges


@pytest.fixture
def working_config(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("CONFIG_FILE", raising=False)
    config_file = tmp_path / "config.yaml"
    config_file.write_text(CONFIG, encoding="utf-8")
    return config_file


def test_loads_config_from_working_directory(working_config):
    settings = load_settings()

    assert settings.me == 123456789
    assert settings.telegram_client.api_id == 12345
    assert settings.channel_forwarding == ROUTES


def test_config_file_overrides_default_path(working_config, monkeypatch):
    alternate = working_config.rename("alternate.yaml")
    working_config.write_text("broken: [", encoding="utf-8")
    monkeypatch.setenv("CONFIG_FILE", alternate.name)

    assert load_settings().channel_forwarding == ROUTES


@pytest.mark.parametrize("filename", ["missing.yaml", "directory.yaml"])
def test_unavailable_path_does_not_fall_back_to_default(
    working_config, monkeypatch, filename
):
    (working_config.parent / "directory.yaml").mkdir()
    monkeypatch.setenv("CONFIG_FILE", filename)

    with pytest.raises(
        ConfigurationError, match=f"Cannot read configuration {filename}"
    ):
        load_settings()


@pytest.mark.parametrize(
    ("document", "diagnostic"),
    [
        pytest.param("channel_forwarding: [\n", r":2:1:", id="syntax"),
        pytest.param(
            "channel_forwarding:\n  1: [2]\n  1: [3]\n",
            r":3:3: duplicate key 1",
            id="channel-key",
        ),
        pytest.param(
            "channel_forwarding:\n  1:\n    42: [2]\n    42: [3]\n",
            r":4:5: duplicate key 42",
            id="topic-key",
        ),
    ],
)
def test_invalid_yaml_reports_location(tmp_path, monkeypatch, document, diagnostic):
    config_file = tmp_path / "config.yaml"
    config_file.write_text(document, encoding="utf-8")
    monkeypatch.setenv("CONFIG_FILE", str(config_file))

    with pytest.raises(ConfigurationError, match=rf"config\.yaml{diagnostic}"):
        load_settings()


@pytest.mark.parametrize(
    ("environment", "document", "diagnostics"),
    [
        pytest.param(
            {},
            CONFIG.replace(str(CHANNEL_A), str(CHANNEL_C)),
            ("config.yaml", "routing cycle: -1000000000003 -> -1000000000003"),
            id="invalid-routes",
        ),
        pytest.param(
            {"CONFIG_FILE": "missing.yaml"},
            CONFIG,
            ("Cannot read configuration missing.yaml",),
            id="missing-file",
        ),
        pytest.param(
            {},
            CONFIG.replace("api_id: 12345", "api_id: 0"),
            ("config.yaml", "telegram_client.api_id"),
            id="zero-api-id",
        ),
        pytest.param(
            {},
            CONFIG.replace("api_id: 12345", f"api_id: {2**31}"),
            ("config.yaml", "telegram_client.api_id"),
            id="api-id-out-of-range",
        ),
    ],
)
def test_entry_point_rejects_bad_config_before_connecting(
    tmp_path, environment, document, diagnostics
):
    (tmp_path / "config.yaml").write_text(document, encoding="utf-8")

    result = subprocess.run(
        [sys.executable, "-m", "khassan_o_vbot"],
        cwd=tmp_path,
        env={"PYTHONPATH": str(PROJECT_ROOT)} | environment,
        capture_output=True,
        text=True,
        timeout=15,
    )

    assert result.returncode != 0
    for diagnostic in diagnostics:
        assert diagnostic in result.stderr
    assert "Starting telegram" not in result.stderr


@pytest.mark.parametrize("from_dotenv", [False, True])
def test_startup_passes_settings_and_credentials_to_workers(
    working_config, monkeypatch, from_dotenv
):
    started = {}

    async def run_client(settings, credentials):
        started["client"] = settings, credentials

    async def run_bot(me, credentials, *, shutdown):
        started["bot"] = me, credentials

    with monkeypatch.context() as patch:
        patch.setattr(client, "forward_channel_posts", run_client)
        patch.setattr(bot, "serve", run_bot)
        environment = {
            "TELEGRAM_CLIENT_STRING_SESSION": "test-session",
            "TELEGRAM_CLIENT_API_HASH": "test-hash",
            "TELEGRAM_BOT_TOKEN": "test-token",
        }
        if from_dotenv:
            dotenv = working_config.with_name(".env.example")
            dotenv.write_text(
                "export TELEGRAM_CLIENT_STRING_SESSION=test-session\n"
                "export TELEGRAM_CLIENT_API_HASH=dotenv-hash\n"
                "export TELEGRAM_BOT_TOKEN=test-token\n",
                encoding="utf-8",
            )
            for credentials in (TelegramClientCredentials, TelegramBotCredentials):
                assert credentials.model_config["env_file"] == ".env"
                patch.setitem(credentials.model_config, "env_file", dotenv)
            environment = {"TELEGRAM_CLIENT_API_HASH": "test-hash"}
        patch.setattr(os, "environ", environment)
        assert app.main() == 0

    assert set(started) == {"client", "bot"}
    settings, client_credentials = started["client"]
    assert settings.telegram_client.api_id == 12345
    assert settings.channel_forwarding == ROUTES
    assert client_credentials.string_session == "test-session"
    assert client_credentials.api_hash == "test-hash"
    me, bot_credentials = started["bot"]
    assert me == 123456789
    assert bot_credentials.token == "test-token"
