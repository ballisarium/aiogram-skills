# Prove which handler wins

The handlers return markers rather than calling Telegram. These are dispatcher
results, not outgoing chat messages. Run this block as a script to check a match,
a fallback and an unhandled edit. Replace the routers with the real registration
order when debugging; use a fake session if any handler makes API calls.

<!-- example: main -->
```python
import asyncio
from datetime import datetime, timezone

from aiogram import Bot, Dispatcher, F, Router
from aiogram.dispatcher.event.bases import UNHANDLED
from aiogram.types import Chat, Message, Update, User

def make_dispatcher() -> Dispatcher:
    features, fallback = Router(name="features"), Router(name="fallback")

    @features.message(F.text == "ping")
    async def ping(message: Message) -> str:
        return "ping"

    @fallback.message()
    async def unknown(message: Message) -> str:
        return "fallback"

    dispatcher = Dispatcher()
    dispatcher.include_routers(features, fallback)
    return dispatcher


def update(text: str | None) -> Update:
    user = User(id=1, is_bot=False, first_name="Test")
    chat = Chat(id=1, type="private")
    now = datetime.now(timezone.utc)
    message = Message(message_id=1, date=now, chat=chat, from_user=user, text=text)
    return Update(update_id=1, message=message)


async def check() -> None:
    dispatcher = make_dispatcher()
    try:
        async with Bot("123456:TEST") as bot:
            assert await dispatcher.feed_update(bot, update("ping")) == "ping"
            assert await dispatcher.feed_update(bot, update("other")) == "fallback"
            edited = Update(update_id=2, edited_message=update("ping").message)
            assert await dispatcher.feed_update(bot, edited) is UNHANDLED
    finally:
        await dispatcher.emit_shutdown()


if __name__ == "__main__":
    asyncio.run(check())
```
