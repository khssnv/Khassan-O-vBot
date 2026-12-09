import pytest
from aiogram.methods import SendMessage
from aiogram.types import PhotoSize

from khassan_o_vbot.__main__ import create_dispatcher

pytestmark = pytest.mark.asyncio


@pytest.fixture
def bot_dispatcher(bot_blueprint):
    return create_dispatcher(bot_blueprint.users[0].id)


@pytest.mark.parametrize(
    ("text", "handler"),
    [
        pytest.param("/me", "me_cmd", id="command"),
        pytest.param("hello", "handler", id="plain-text"),
    ],
)
async def test_bot_echoes_text(bot_env, bot_user, bot_chat, text, handler):
    await bot_user.send(text)

    bot_env.assert_handled_by(handler)
    assert bot_chat.messages[-1].from_user.id == bot_env.bot.id
    assert bot_chat.messages[-1].text == text


async def test_bot_ignores_photo_without_text(bot_env, bot_user):
    photo = PhotoSize(file_id="file", file_unique_id="unique", width=10, height=10)

    await bot_user.send(fields={"photo": [photo]})

    (route,) = bot_env.assert_unhandled()
    assert route.exception is None
    assert bot_env.calls.count(SendMessage) == 0


async def test_bot_sends_silent_lifecycle_notifications(
    bot_dispatcher, bot_env, bot_chat
):
    await bot_dispatcher.emit_startup(bot=bot_env.bot)
    await bot_dispatcher.emit_shutdown(bot=bot_env.bot)

    assert [
        (call.chat_id, call.text, call.disable_notification)
        for call in bot_env.calls.all(SendMessage)
    ] == [(bot_chat.id, "Started.", True), (bot_chat.id, "Terminating...", True)]
