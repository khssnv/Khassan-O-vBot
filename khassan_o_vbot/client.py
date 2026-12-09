import asyncio
import logging
from collections import defaultdict

from telethon import TelegramClient, events

from khassan_o_vbot.settings import (
    GENERAL_TOPIC_ID,
    Settings,
    TelegramClientCredentials,
    iter_destinations,
)


async def forward_channel_posts(
    settings: Settings, credentials: TelegramClientCredentials
):
    logging.info("Starting telegram client")

    client = TelegramClient(
        credentials.session,
        settings.telegram_client.api_id,
        credentials.api_hash,
        proxy=None,
    )

    destinations_by_source: defaultdict[int, list[tuple[int, int | None]]] = (
        defaultdict(list)
    )
    for destination, topic, source_ids in iter_destinations(
        settings.channel_forwarding
    ):
        for source in source_ids:
            destinations_by_source[source].append((destination, topic))
    sources = tuple(destinations_by_source)

    dialog_load_lock = asyncio.Lock()
    dialogs_loaded = False

    async def resolve_destination(destination: int):
        nonlocal dialogs_loaded
        dialogs_already_loaded = dialogs_loaded
        try:
            return await client.get_input_entity(destination)
        except ValueError:
            if dialogs_already_loaded:
                raise
            async with dialog_load_lock:
                if not dialogs_loaded:
                    # Fetch access hashes for channels known to the account.
                    await client.get_dialogs()
                    dialogs_loaded = True
        return await client.get_input_entity(destination)

    # TODO: Preserve media groups when forwarding albums. Telegram can deliver
    # items far apart, so a fixed timeout can split a group. Telethon's Album
    # event can miss a lone item. Pending items must survive disconnects.
    # https://github.com/LonamiWebs/Telethon/issues/4075
    @client.on(events.NewMessage(chats=sources, incoming=True))
    async def forward_message(event):
        message = event.message
        source = event.chat_id
        for destination, topic in destinations_by_source.get(source, ()):
            top_msg_id = topic if topic != GENERAL_TOPIC_ID else None
            try:
                input_entity = await resolve_destination(destination)
                forwarded_message = await client.forward_messages(
                    input_entity, message, top_msg_id=top_msg_id
                )
            except Exception:
                logging.exception(
                    "Forward failed: source=%s publication=%s destination=%s topic=%s",
                    source,
                    message.id,
                    destination,
                    topic,
                )
            else:
                if forwarded_message is None:
                    logging.error(
                        "Incomplete forward: source=%s publication=%s destination=%s "
                        "topic=%s",
                        source,
                        message.id,
                        destination,
                        topic,
                    )

    async with client:
        await client.run_until_disconnected()


def run(settings: Settings, credentials: TelegramClientCredentials):
    logging.basicConfig(level=logging.INFO)
    asyncio.run(forward_channel_posts(settings, credentials))
