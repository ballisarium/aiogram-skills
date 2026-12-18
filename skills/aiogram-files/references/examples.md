# Downloads and reuse

## Small files in memory

This destination counts bytes written during a sequential download. The example's
limit is an application budget, not Telegram's. For larger files, use the project's
private staging area and apply a byte limit there instead.

```python
from io import BytesIO

from aiogram import Bot
from aiogram.types import Document

class BoundedBuffer(BytesIO):
    def __init__(self, limit: int) -> None:
        super().__init__()
        self.limit = limit

    def write(self, data: bytes) -> int:
        if self.tell() + len(data) > self.limit:
            raise ValueError("document exceeds memory budget")
        return super().write(data)

async def download_small(bot: Bot, document: Document, limit: int = 1_000_000) -> bytes:
    if limit < 1:
        raise ValueError("limit must be positive")
    if document.file_size is not None and document.file_size > limit:
        raise ValueError("document exceeds memory budget")
    with BoundedBuffer(limit) as buffer:
        await bot.download(document, destination=buffer, chunk_size=min(limit, 65536))
        return buffer.getvalue()
```

## Sending a photo again

A single-process, photo-only application cache. Key it by a stable revision, not the
filename. On a known invalid ID, forget only the specific cached entry and surface
the error. Other request failures say nothing about the file. Telegram error wording
is not a stable protocol; use a narrow match for an observed rejection.

```python
from aiogram import Bot
from aiogram.exceptions import TelegramBadRequest
from aiogram.types import FSInputFile, Message

class FileIdCache:
    def __init__(self) -> None:
        self.ids: dict[tuple[int, str], str] = {}

    def get(self, bot: Bot, key: str) -> str | None:
        return self.ids.get((bot.id, key))

    def remember(self, bot: Bot, key: str, file_id: str) -> None:
        self.ids[bot.id, key] = file_id

    def discard(self, bot: Bot, key: str, expected: str) -> None:
        if self.get(bot, key) == expected:
            self.ids.pop((bot.id, key), None)

cache = FileIdCache()

async def send_cached_photo(bot: Bot, chat_id: int, key: str, path: str) -> Message:
    cached = cache.get(bot, key)
    try:
        sent = await bot.send_photo(chat_id=chat_id, photo=cached or FSInputFile(path))
    except TelegramBadRequest as exc:
        if cached and "wrong file identifier" in exc.message.casefold():
            cache.discard(bot, key, cached)
        raise
    if sent.photo:
        best = max(sent.photo, key=lambda p: p.width * p.height)
        cache.remember(bot, key, best.file_id)
    return sent
```
