# Error handling at the right boundary

## Shared reporting

This observer reports unhandled failures. Register it **after** narrower handlers or
on a final reporting router. Returning consumes the exception. The optional
`apologise` function is an alternative for message flows, not a second observer to
register alongside it. Keep diagnostic frames free of source code, locals and values.

```python
import logging
import traceback

from aiogram import Router
from aiogram.exceptions import ClientDecodeError, TelegramAPIError
from aiogram.types import ErrorEvent

router = Router()
logger = logging.getLogger(__name__)

def report(error: Exception) -> None:
    frames = [f"{frame.name}:{frame.lineno}" for frame in traceback.extract_tb(error.__traceback__)]
    logger.error("%s in %s", type(error).__name__, " > ".join(frames))

@router.error()
async def unhandled(event: ErrorEvent) -> None:
    report(event.exception)

async def apologise(event: ErrorEvent) -> None:
    report(event.exception)
    if event.update.message is not None:
        try:
            await event.update.message.answer("The operation could not be confirmed.")
        except (TelegramAPIError, ClientDecodeError) as exc:
            report(exc)
```

## A known flood rejection versus a lost response

For a direct send with no hidden retries, `False` means this chat doesn't accept messages
from the bot. Everything else propagates: a missing chat, network failures, ambiguous
responses and exhausted budgets. So does a 404, which
[Telegram's server](https://github.com/tdlib/telegram-bot-api/blob/master/telegram-bot-api/Client.cpp)
returns for an unknown method, not for a missing chat. This example assumes the flood
rejection applies to this exact send, not a later step in a workflow.

```python
import asyncio

from aiogram import Bot
from aiogram.exceptions import TelegramForbiddenError, TelegramRetryAfter

async def send_reliably(
    bot: Bot, chat_id: int, text: str, attempts: int = 3, max_wait: float = 2.0
) -> bool:
    if attempts < 1 or max_wait < 0:
        raise ValueError("invalid retry budget")
    for attempt in range(attempts):
        try:
            await bot.send_message(chat_id=chat_id, text=text, parse_mode=None)
            return True
        except TelegramForbiddenError:
            return False
        except TelegramRetryAfter as exc:
            if attempt + 1 == attempts or exc.retry_after > max_wait:
                raise
            max_wait -= exc.retry_after
            await asyncio.sleep(exc.retry_after)
    raise AssertionError("unreachable")
```

## An idempotent edit

Only this specific rejection is an acceptable outcome here. Text matching is a
narrow workaround for a server description, not a general classification mechanism.

```python
from aiogram import Bot
from aiogram.exceptions import TelegramBadRequest

async def ensure_greeting(bot: Bot, chat_id: int, message_id: int) -> bool:
    try:
        await bot.edit_message_text(chat_id=chat_id, message_id=message_id, text="hi")
    except TelegramBadRequest as exc:
        if "message is not modified" not in exc.message.casefold():
            raise
    return True
```
