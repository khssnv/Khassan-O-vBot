import logging
from datetime import UTC, datetime

import pytest
from telethon import TelegramClient, errors, utils
from telethon.crypto import AuthKey
from telethon.sessions import StringSession
from telethon.tl import functions, types

from khassan_o_vbot import client
from khassan_o_vbot.settings import (
    Settings,
    TelegramClientCredentials,
    load_settings,
)

pytestmark = pytest.mark.asyncio

SOURCE_A = -1000000000001
SOURCE_B = -1000000000002
DESTINATION_C = -1000000000003
DESTINATION_D = -1000000000004
UNROUTED_SOURCE = -1000000000009


class OfflineTelegramClient(TelegramClient):
    def __init__(self, session, updates, unavailable, cached_destinations, dialogs):
        super().__init__(session, 12345, "test-hash")
        self._mb_entity_cache.set_self_user(99, False, 1)
        self.cache_channels((SOURCE_A, SOURCE_B, *cached_destinations))
        self.updates = updates
        self.requests = []
        self.unavailable = unavailable
        self.dialogs = dialogs
        self.dialog_requests = 0

    def cache_channels(self, channel_ids):
        self.session.process_entities([
            types.InputPeerChannel(utils.resolve_id(channel_id)[0], access_hash=1)
            for channel_id in channel_ids
        ])

    async def connect(self):
        pass

    async def get_me(self):
        return types.User(id=99, access_hash=1)

    async def disconnect(self):
        pass

    async def run_until_disconnected(self):
        for update in self.updates:
            update._entities = {}
            await self._dispatch_update(update)

    async def get_dialogs(self):
        self.dialog_requests += 1
        self.cache_channels(self.dialogs)

    async def __call__(self, request, *args, **kwargs):
        if isinstance(request, functions.channels.GetChannelsRequest):
            assert all(channel.access_hash == 0 for channel in request.id)
            raise errors.ChannelInvalidError(request=request)
        if not isinstance(request, functions.messages.ForwardMessagesRequest):
            raise AssertionError(f"Unexpected request: {request}")
        source = utils.get_peer_id(request.from_peer)
        destination = utils.get_peer_id(request.to_peer)
        topic = request.top_msg_id
        self.requests.append((source, destination, topic, request.id))
        if (destination, topic) in self.unavailable:
            raise OSError("destination unavailable")
        destination_peer = types.PeerChannel(request.to_peer.channel_id)
        return [
            types.Message(id=message_id, peer_id=destination_peer, message="")
            for message_id in request.id
        ]

    def _get_response_message(self, request, result, input_chat):
        return result


def new_channel_message_update(channel, message_id, *, grouped_id=None, outgoing=False):
    channel_id, peer_type = utils.resolve_id(channel)
    return types.UpdateNewChannelMessage(
        message=types.Message(
            id=message_id,
            peer_id=peer_type(channel_id),
            post=True,
            date=datetime.now(UTC),
            message="Test publication",
            grouped_id=grouped_id,
            out=outgoing,
        ),
        pts=message_id,
        pts_count=1,
    )


@pytest.fixture
def forward(monkeypatch):
    async def run(
        settings,
        updates,
        *,
        unavailable=(),
        cached_destinations=(DESTINATION_C, DESTINATION_D),
        dialogs=(),
    ):
        session = StringSession()
        session.set_dc(2, "192.0.2.1", 443)
        session.auth_key = AuthKey(bytes(range(256)))
        serialized = session.save()
        credentials = TelegramClientCredentials.model_construct(
            string_session=serialized, api_hash="test-hash"
        )
        offline_client = None

        def make_client(session, *args, **kwargs):
            nonlocal offline_client
            assert isinstance(session, StringSession)
            assert session.save() == serialized
            offline_client = OfflineTelegramClient(
                session, updates, unavailable, cached_destinations, dialogs
            )
            return offline_client

        monkeypatch.setattr(client, "TelegramClient", make_client)

        await client.forward_channel_posts(settings, credentials)

        return offline_client

    return run


def forwarding_settings(routes):
    return Settings.model_validate({
        "me": 99,
        "telegram_client": {"api_id": 12345},
        "channel_forwarding": routes,
    })


@pytest.mark.parametrize(
    ("cached_destinations", "dialogs", "dialog_requests"),
    [
        pytest.param((DESTINATION_C, DESTINATION_D), (), 0, id="cached"),
        pytest.param((), (DESTINATION_C, DESTINATION_D), 1, id="from-dialogs"),
    ],
)
async def test_two_sources_with_shared_destination(
    forward, cached_destinations, dialogs, dialog_requests
):
    client = await forward(
        forwarding_settings({
            DESTINATION_C: [SOURCE_A],
            DESTINATION_D: [SOURCE_A, SOURCE_B],
        }),
        [
            new_channel_message_update(SOURCE_A, 10),
            new_channel_message_update(SOURCE_B, 20),
            new_channel_message_update(UNROUTED_SOURCE, 30),
        ],
        cached_destinations=cached_destinations,
        dialogs=dialogs,
    )

    assert client.requests == [
        (SOURCE_A, DESTINATION_C, None, [10]),
        (SOURCE_A, DESTINATION_D, None, [10]),
        (SOURCE_B, DESTINATION_D, None, [20]),
    ]
    assert client.dialog_requests == dialog_requests


async def test_unresolved_destination_does_not_stop_other_routes(forward, caplog):
    with caplog.at_level(logging.ERROR):
        client = await forward(
            forwarding_settings({DESTINATION_C: [SOURCE_A], DESTINATION_D: [SOURCE_A]}),
            [
                new_channel_message_update(SOURCE_A, 10),
                new_channel_message_update(SOURCE_A, 11),
            ],
            cached_destinations=(),
            dialogs=(DESTINATION_D,),
        )

    assert client.requests == [
        (SOURCE_A, DESTINATION_D, None, [10]),
        (SOURCE_A, DESTINATION_D, None, [11]),
    ]
    assert client.dialog_requests == 1
    assert caplog.messages == [
        f"Forward failed: source={SOURCE_A} publication={message_id}"
        f" destination={DESTINATION_C} topic=None"
        for message_id in (10, 11)
    ]


async def test_single_updates_are_routed_to_separate_topics_in_one_supergroup(forward):
    client = await forward(
        forwarding_settings({
            DESTINATION_D: {1: [SOURCE_A], 42: [SOURCE_A, SOURCE_B], 43: [SOURCE_B]},
        }),
        [
            new_channel_message_update(SOURCE_A, 10),
            new_channel_message_update(SOURCE_B, 20),
        ],
    )

    assert client.requests == [
        (SOURCE_A, DESTINATION_D, None, [10]),
        (SOURCE_A, DESTINATION_D, 42, [10]),
        (SOURCE_B, DESTINATION_D, 42, [20]),
        (SOURCE_B, DESTINATION_D, 43, [20]),
    ]


async def test_album_items_are_forwarded_individually(forward):
    client = await forward(
        forwarding_settings(
            {DESTINATION_C: [SOURCE_A], DESTINATION_D: {42: [SOURCE_A, SOURCE_B]}}
        ),
        [
            new_channel_message_update(SOURCE_A, 12, grouped_id=100),
            new_channel_message_update(SOURCE_B, 20, grouped_id=100),
            new_channel_message_update(SOURCE_A, 11, grouped_id=100, outgoing=True),
            new_channel_message_update(SOURCE_A, 10, grouped_id=100),
        ],
    )

    assert client.requests == [
        (SOURCE_A, DESTINATION_C, None, [12]),
        (SOURCE_A, DESTINATION_D, 42, [12]),
        (SOURCE_B, DESTINATION_D, 42, [20]),
        (SOURCE_A, DESTINATION_C, None, [10]),
        (SOURCE_A, DESTINATION_D, 42, [10]),
    ]


async def test_failure_in_one_destination_does_not_stop_forwarding(forward, caplog):
    with caplog.at_level(logging.ERROR):
        client = await forward(
            forwarding_settings({DESTINATION_D: {42: [SOURCE_A], 43: [SOURCE_A]}}),
            [new_channel_message_update(SOURCE_A, 10)],
            unavailable={(DESTINATION_D, 42)},
        )

    assert client.requests == [
        (SOURCE_A, DESTINATION_D, 42, [10]),
        (SOURCE_A, DESTINATION_D, 43, [10]),
    ]
    assert caplog.messages == [
        f"Forward failed: source={SOURCE_A} publication=10"
        f" destination={DESTINATION_D} topic=42"
    ]


async def test_route_from_config_forwards_only_incoming_posts_from_both_sources(
    forward, tmp_path, monkeypatch
):
    config_file = tmp_path / "config.yaml"
    config_file.write_text(
        """\
me: 99
telegram_client:
  api_id: 12345
channel_forwarding:
  -1000000000004: [-1000000000001, -1000000000002]
""",
        encoding="utf-8",
    )
    monkeypatch.setenv("CONFIG_FILE", str(config_file))

    client = await forward(
        load_settings(),
        [
            new_channel_message_update(SOURCE_A, 10),
            new_channel_message_update(SOURCE_B, 20),
            new_channel_message_update(SOURCE_B, 21, outgoing=True),
        ],
    )

    assert client.requests == [
        (SOURCE_A, DESTINATION_D, None, [10]),
        (SOURCE_B, DESTINATION_D, None, [20]),
    ]
