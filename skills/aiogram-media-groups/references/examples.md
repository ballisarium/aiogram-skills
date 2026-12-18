# Albums

## Formatted caption

```python
from aiogram.types import FSInputFile, Message
from aiogram.utils.formatting import Bold, Text
from aiogram.utils.media_group import MediaGroupBuilder

async def send_album(message: Message) -> None:
    text, entities = Text("Report for ", Bold("July")).render()
    album = MediaGroupBuilder(caption=text, caption_entities=entities)
    album.add_photo(media=FSInputFile("chart-1.png"))
    album.add_photo(media=FSInputFile("chart-2.png"))
    await message.answer_media_group(media=album.build())
```

## Concurrent arrivals in one event loop

Application code for ordinary non-business chats with **concurrent** update tasks.
This demo holds each item briefly. Only the last task of the current bucket dispatches;
the handler gets the first sorted message and the full list, but middleware data such
as `event_update` still describes the triggering update. Use this only where that is
appropriate. A late arrival starts a new bucket. Cancellation of the last task abandons
that batch. Don't use this as durable intake or with serial processing. Message
middleware runs **inside** the dispatcher's FSM isolation. When a per-chat lock
is active, store each part and return promptly; settle the group outside that lock.

```python
import asyncio
from typing import Any

from aiogram import BaseMiddleware, Router
from aiogram.types import Message

class AlbumMiddleware(BaseMiddleware):
    def __init__(self, latency: float = 0.6) -> None:
        self.latency = latency
        self.parts: dict[tuple[int, int, str], list[Message]] = {}

    async def __call__(self, handler: Any, event: Message, data: dict[str, Any]) -> Any:
        if event.media_group_id is None:
            return await handler(event, data)

        key = (data["bot"].id, event.chat.id, event.media_group_id)
        items = self.parts.setdefault(key, [])
        if any(item.message_id == event.message_id for item in items):
            return None
        items.append(event)
        try:
            await asyncio.sleep(self.latency)
        except asyncio.CancelledError:
            if self.parts.get(key) is items and items[-1] is event:
                self.parts.pop(key)
            raise
        if self.parts.get(key) is not items or items[-1] is not event:
            return None
        self.parts.pop(key)
        items.sort(key=lambda item: item.message_id)
        return await handler(items[0], {**data, "album": items})

router = Router()
router.message.outer_middleware(AlbumMiddleware())
```

## Echo a photo batch

Use `make_echo_router(AlbumMiddleware())` **instead of** the demonstration router.
The filter leaves ordinary messages alone. This example explicitly rejects mixed albums
and treats a single late photo as a separate send. Choose the policy for your bot.

```python
from aiogram import BaseMiddleware, F, Router
from aiogram.types import InputMediaPhoto, Message

def make_echo_router(album_middleware: BaseMiddleware) -> Router:
    router = Router()
    router.message.outer_middleware(album_middleware)

    @router.message(F.media_group_id)
    async def echo(message: Message, album: list[Message]) -> None:
        photos = [
            InputMediaPhoto(media=max(item.photo, key=lambda p: p.width * p.height).file_id)
            for item in album if item.photo and not getattr(item, "live_photo", None)
        ]
        if len(photos) != len(album):
            await message.answer("Only photo albums are supported.")
        elif len(photos) == 1:
            await message.answer_photo(photos[0].media)
        elif 2 <= len(photos) <= 10:
            await message.answer_media_group(media=photos)
        else:
            raise ValueError("invalid album size")

    return router
```
