# Portable offline dispatcher test

This application fake records method objects **before** HTTP serialisation. It does
not resolve every bot default. It models only a basic private-chat text response;
configure other results explicitly. Rebuild the dispatcher for each test. Run the
block as a script, or use pytest-asyncio with `--asyncio-mode=auto`.

<!-- example: main -->
```python
import asyncio
from datetime import datetime, timezone
from typing import Any

from aiogram import Bot, Dispatcher
from aiogram.client.session.base import BaseSession
from aiogram.filters import CommandStart
from aiogram.methods import SendMessage, TelegramMethod
from aiogram.types import Chat, Message, Update, User

class RecordingSession(BaseSession):
    def __init__(self) -> None:
        super().__init__()
        self.calls: list[TelegramMethod[Any]] = []
        self.results: dict[str, Any] = {}

    def will_return(self, method_name: str, value: Any) -> None:
        self.results[method_name] = value

    async def make_request(self, bot, method, timeout=None):
        self.calls.append(method)
        name = type(method).__name__
        if name in self.results:
            result = self.results[name]
            if isinstance(result, BaseException):
                raise result
            if isinstance(result, list):
                return [item.as_(bot) if isinstance(item, Message) else item for item in result]
            return result.as_(bot) if isinstance(result, Message) else result
        if not isinstance(method, SendMessage) or not isinstance(method.chat_id, int):
            raise AssertionError(f"Configure a result for {name}")
        return Message(
            message_id=len(self.calls), date=datetime.now(timezone.utc),
            chat=Chat(id=method.chat_id, type="private"), text=method.text,
        ).as_(bot)

    async def stream_content(self, *args, **kwargs):
        raise AssertionError("Unexpected download")
        yield b""  # async generator, like BaseSession.stream_content

    async def close(self) -> None:
        pass

async def test_start_greets() -> None:
    dp = Dispatcher()

    @dp.message(CommandStart())
    async def greet(message: Message) -> None:
        await message.answer("Hello!", parse_mode=None)

    session = RecordingSession()
    try:
        async with Bot("123456:TEST", session=session) as bot:
            message = Message(
                message_id=42, date=datetime.now(timezone.utc), text="/start",
                chat=Chat(id=1, type="private"),
                from_user=User(id=1, is_bot=False, first_name="Test"),
            )
            await dp.feed_update(bot, Update(update_id=1, message=message))
            assert len(session.calls) == 1
            call = session.calls[0]
            assert isinstance(call, SendMessage)
            assert (call.chat_id, call.text, call.parse_mode) == (1, "Hello!", None)
    finally:
        await dp.emit_shutdown()

if __name__ == "__main__":
    asyncio.run(test_start_greets())
```

For a rejection use `session.will_return("SendMessage", exception)` before dispatch.
For callbacks test both ordinary and inaccessible targets. When a manually built
update is rebound to a bot, aiogram can serialise and revalidate it. Since
[3.33](https://docs.aiogram.dev/en/v3.34.0/changelog.html) even a `Message` fixture
with text can become an `InaccessibleMessage` at that boundary if its date is zero.
