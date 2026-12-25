---
name: aiogram-keyboards
description: >
  Use when laying out aiogram 3 inline or reply keyboards, page buttons, Mini App buttons or
  editing an existing message. For what a menu offers and where Back leads use
  aiogram-bot-logic. For decoding taps use aiogram-callback-data.
metadata:
  aiogram: "3.34.0"
  bot_api: "10.5"
  python: ">=3.11,<3.16"
  source: https://github.com/aiogram/aiogram
  documentation: https://docs.aiogram.dev/en/v3.34.0/utils/keyboard.html
  verified: "2026-12-18"
---

# Choose the interaction first

This guide covers buttons and edits. If the question is which screens to show or where Back
goes, start with [bot logic](../aiogram-bot-logic/SKILL.md), if installed.

| What the user should do | Use |
|---|---|
| Send ordinary input | `ReplyKeyboardMarkup(keyboard=[[...]])` → a message, not a callback. Remove it with `ReplyKeyboardRemove()` on a new send. |
| Act on this message | `InlineKeyboardMarkup(inline_keyboard=[[...]])` with one action per button: `callback_data`, `url`, `web_app`, etc. Check chat restrictions. |
| Navigate a dynamic list | Build fresh rows with `InlineKeyboardBuilder`, then `adjust(...)` and `as_markup()`. Validate page bounds against current data. |

Use explicit rows for static layouts. In a builder call `adjust(...)` for the list first,
then add the footer with `row(...)`. Never mix reply and inline builders. Inline
`web_app` buttons need a private user–bot chat and don't work on business or ephemeral
messages. Check newer options against the installed version: `disabled` takes a
`DisabledButton`, not a boolean. Show the applied selection, not just the requested one.

## Update the right surface

Use `edit_text` for text, `edit_caption` for a caption, `edit_media` for media and
`edit_reply_markup` for controls only. A new photo takes its caption along:
`edit_media(InputMediaPhoto(media=..., caption=...))`. An ephemeral message has
`message_id` 0 and its own `edit_ephemeral_*` methods. Supply the intended inline keyboard on edits.
Keep the actual message ID and business context. Inline-only targets need the
corresponding `bot.edit_message_*` with `inline_message_id`; success can be `True`.

This chat-only clock updates just the button. The same edit works under a photo:

```python
from datetime import datetime, timezone

from aiogram import F, Router
from aiogram.exceptions import TelegramBadRequest
from aiogram.filters import Command
from aiogram.types import CallbackQuery, InlineKeyboardMarkup, Message
from aiogram.utils.keyboard import InlineKeyboardBuilder

router = Router()

def clock_menu() -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    now = datetime.now(timezone.utc).strftime("%H:%M:%S")
    builder.button(text=f"{now} UTC · Refresh", callback_data="refresh")
    return builder.as_markup()

@router.message(Command("clock"))
async def clock(message: Message) -> None:
    await message.answer("World clock", reply_markup=clock_menu())

@router.callback_query(F.data == "refresh")
async def refresh(callback: CallbackQuery) -> None:
    await callback.answer()
    if not isinstance(callback.message, Message):  # too old to edit
        if callback.message:
            await callback.message.answer("World clock", reply_markup=clock_menu())
        return
    try:
        await callback.message.edit_reply_markup(reply_markup=clock_menu())
    except TelegramBadRequest as exc:
        if "message is not modified" not in exc.message.casefold():
            raise
```

Test a valid tap, an unrelated callback and an inaccessible message. Check the exact
target and rendered rows. An arbitrary edit failure is not permission to delete or resend.

[Builders](https://docs.aiogram.dev/en/v3.34.0/utils/keyboard.html) ·
[Inline buttons](https://core.telegram.org/bots/api#inlinekeyboardbutton) ·
[Edit rules](https://core.telegram.org/bots/api#updating-messages)
