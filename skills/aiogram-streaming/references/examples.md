# Streaming patterns

## Private drafts with a stop button

Check for **both** the method arguments and the stop observer in the installed
release. This single-process example consumes paced, cumulative plain-text snapshots
that fit one message. The producer must observe the event to interrupt slow work.
Use a fresh non-zero draft ID per generation. Stop handling needs to run concurrently;
don't keep a shared FSM lock for the lifetime of the stream.

```python
import asyncio
from collections.abc import AsyncIterator, Callable

from aiogram import Bot, Router
from aiogram.types import Message, MessageGenerationStopped

router = Router()
active: dict[tuple[int, int, int | None, int], asyncio.Event] = {}

@router.stopped_message_generation()
async def on_stop(event: MessageGenerationStopped, bot: Bot) -> None:
    key = (bot.id, event.chat.id, event.message_thread_id, event.draft_id)
    signal = active.get(key)
    if signal is not None:
        signal.set()

async def send_drafts(
    bot: Bot, chat_id: int, draft_id: int,
    snapshots: Callable[[asyncio.Event], AsyncIterator[str]],
    thread_id: int | None = None,
) -> Message | None:
    key = (bot.id, chat_id, thread_id, draft_id)
    if not draft_id or key in active:
        raise ValueError("use a unique non-zero draft ID")
    stopped = active[key] = asyncio.Event()
    text = ""
    try:
        async for text in snapshots(stopped):
            if stopped.is_set():
                return None
            await bot.send_message_draft(
                chat_id=chat_id, message_thread_id=thread_id, draft_id=draft_id,
                text=text, parse_mode=None, can_stop=True,
            )
    finally:
        active.pop(key)
    if stopped.is_set() or not text:
        return None
    return await bot.send_message(
        chat_id=chat_id, message_thread_id=thread_id, text=text, parse_mode=None
    )
```

The cancellation window ends when the stream leaves `active`. An in-flight draft
cannot be recalled. For replicas, use the application's shared job state instead
of a process-local map. A lost response to the final send is not proof of failure.

## Coalesced edits for an ordinary chat

This variant consumes **deltas** and returns the original message as a target handle,
not a snapshot of its final content. The caller owns the placeholder on failure or
cancellation. The budget and interval are example policies, not Telegram guarantees.
For topics or business chats, preserve the additional destination fields.

```python
import asyncio
import time
from collections.abc import AsyncIterator

from aiogram import Bot
from aiogram.exceptions import TelegramBadRequest, TelegramRetryAfter
from aiogram.types import Message

async def stream_by_editing(
    bot: Bot, chat_id: int, chunks: AsyncIterator[str]
) -> Message:
    interval = 1.2
    shown = "…"
    message = await bot.send_message(chat_id=chat_id, text=shown, parse_mode=None)
    next_edit = time.monotonic() + interval

    async def flush(text: str) -> None:
        nonlocal shown, next_edit
        if text == shown:
            return
        await asyncio.sleep(max(0.0, next_edit - time.monotonic()))
        budget = 3
        for attempt in range(3):
            try:
                await bot.edit_message_text(
                    chat_id=chat_id, message_id=message.message_id,
                    text=text, parse_mode=None,
                )
            except TelegramRetryAfter as exc:
                if attempt == 2 or exc.retry_after > budget:
                    raise
                budget -= exc.retry_after
                await asyncio.sleep(exc.retry_after)
                continue
            except TelegramBadRequest as exc:
                if "message is not modified" not in exc.message.casefold():
                    raise
            shown = text
            next_edit = time.monotonic() + interval
            return

    buffer = ""
    async for chunk in chunks:
        buffer += chunk
        if len(buffer) > 4096:
            raise ValueError("split long output upstream")
        if buffer and time.monotonic() >= next_edit:
            await flush(buffer)
    await flush(buffer or "No output was produced.")
    return message
```

Split long results before sending or choose a document instead. Don't have a status
task and a final writer race to edit the same message.
