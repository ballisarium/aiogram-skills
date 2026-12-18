---
name: aiogram-rate-limits
description: >
  Use when aiogram 3 hits TelegramRetryAfter, HTTP 429 or flood control, or when
  pacing broadcasts, frequent edits or user input. Not a general network retry policy.
metadata:
  aiogram: "3.34.0"
  bot_api: "10.5"
  python: ">=3.11,<3.16"
  source: https://github.com/aiogram/aiogram
  documentation: https://docs.aiogram.dev/en/v3.34.0/dispatcher/errors.html
  verified: "2026-12-18"
---

# Separate inbound throttling from outbound flood control

- **Incoming spam:** apply an application policy keyed by user, chat or action.
  A middleware that drops a callback still needs to answer it. Don't assume a built-in
  `Dispatcher.throttle` in aiogram 3.
- **Outgoing traffic:** pace calls across workers sharing the limit. A semaphore limits
  concurrency, not calls per second. Coalesce progress edits and isolate busy chats
  so one target doesn't starve the rest. Don't enable paid broadcasts implicitly.
- **A rejected request:** use `TelegramRetryAfter.retry_after` in seconds. Retry just
  that operation, not the whole handler. A timeout or lost response isn't a rejection.

[Telegram's FAQ](https://core.telegram.org/bots/faq#my-bot-is-hitting-limits-how-do-i-avoid-this)
suggests roughly one message per second per chat, 20 per minute in a group and about
30 per second for free bulk notifications. These aren't guaranteed per-method quotas.

## Short waits only

This application helper takes a factory for a **fresh** awaitable. Use only when the
call can safely be repeated after a known flood rejection. Its limits are examples.

```python
import asyncio
from collections.abc import Awaitable, Callable
from typing import TypeVar

from aiogram.exceptions import TelegramRetryAfter

T = TypeVar("T")

async def with_flood_retry(
    call: Callable[[], Awaitable[T]], attempts: int = 3, max_wait: float = 2.0
) -> T:
    if attempts < 1 or max_wait < 0:
        raise ValueError("invalid retry budget")
    for attempt in range(attempts):
        try:
            return await call()
        except TelegramRetryAfter as exc:
            if attempt + 1 == attempts or exc.retry_after > max_wait:
                raise
            max_wait -= exc.retry_after
            await asyncio.sleep(exc.retry_after)
    raise AssertionError("unreachable")
```

A long sleep can hold an FSM lock or worker. Hand the delay back to the caller
or existing scheduler instead. Check two consecutive rejections: the total wait
stays bounded, the final exception is visible and completed sends aren't repeated.

[Exceptions](https://docs.aiogram.dev/en/v3.34.0/dispatcher/errors.html) ·
[Response parameters](https://core.telegram.org/bots/api#responseparameters)
