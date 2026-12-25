---
name: aiogram-callback-data
description: >
  Use when an aiogram 3 inline button spins, runs twice or fails with BUTTON_DATA_INVALID.
  Build and handle CallbackQuery payloads, CallbackData filters and stale taps. For layout
  alone use aiogram-keyboards.
metadata:
  aiogram: "3.34.0"
  bot_api: "10.5"
  python: ">=3.11,<3.16"
  source: https://github.com/aiogram/aiogram
  documentation: https://docs.aiogram.dev/en/v3.34.0/dispatcher/filters/callback_data.html
  verified: "2026-12-18"
---

# From button to action

Follow one button from the code that creates it to the handler that consumes it.
A URL or reply-keyboard button doesn't send `callback_data`.

- A fixed action can use a string and `F.data == "refresh"`. For structured data,
  share a `CallbackData` class between producer and filter. Keep the prefix unique
  and fields small. Builders pack the object; a raw `InlineKeyboardButton` needs
  `.pack()`. The number and order of fields and the separator are part of the wire format:
  a new field, even with a default, rejects buttons already sent. Change the prefix then.
  Before 3.19 an empty string in a field like `query: str = ""` didn't unpack, so the tap
  matched no handler.
- Telegram allows **1–64 UTF-8 bytes**, including prefix and separators. Use an ID,
  not user text or a secret. Test the largest actual value and round-trip it.

```python
from aiogram import Router
from aiogram.filters.callback_data import CallbackData
from aiogram.types import CallbackQuery, InlineKeyboardButton

class Page(CallbackData, prefix="pg"):
    number: int

payload = Page(number=999).pack()
button = InlineKeyboardButton(text="Last", callback_data=payload)
assert 1 <= len(payload.encode()) <= 64
assert Page.unpack(payload).number == 999

router = Router()

@router.callback_query(Page.filter())
async def page(query: CallbackQuery, callback_data: Page) -> None:
    await query.answer(f"Page {callback_data.number}")
```

## Handle a real tap

- Check `query.from_user`, target, bounds and current permissions before acting.
  Parsing is not authorisation. For a one-shot action, atomically move the matching
  order from pending to processing **only if** owner, revision and status still match.
  Only the winner acts. Key this by the order, not `query.id`: two taps get different
  query IDs. Removing the keyboard isn't a lock.
- Answer promptly, including rejected taps. Choose **one** owner: `await query.answer()`
  or configured [callback middleware](https://docs.aiogram.dev/en/v3.34.0/utils/callback_answer.html).
  An edit doesn't stop the spinner. Acknowledge before slow work; report later failures separately.
- `query.message` may be inaccessible or absent. Edit an accessible `Message` or
  use `inline_message_id` if supported. Bot API 10.5 settings can select the latter
  even for bot-sent messages. Don't guess the chat from the sender.
- Put a stale-data fallback after specific handlers, including child routers. An unfiltered
  handler registered earlier takes every tap. Test malformed data, an old menu and a repeated
  tap: feedback, no unintended changes.

If installed: [bot logic](../aiogram-bot-logic/SKILL.md) for what an old button opens and what
a second tap shows, [routing](../aiogram-routing/SKILL.md) for handler order.

[Factory and filter](https://docs.aiogram.dev/en/v3.34.0/dispatcher/filters/callback_data.html) ·
[CallbackQuery](https://core.telegram.org/bots/api#callbackquery) ·
[Button limits](https://core.telegram.org/bots/api#inlinekeyboardbutton)
