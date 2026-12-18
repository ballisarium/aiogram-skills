---
name: aiogram-streaming
description: >
  Use when an aiogram 3 Telegram bot streams generated text, shows typing or progress,
  edits too often, loses the last chunk or needs draft cancellation. Not file streaming.
metadata:
  aiogram: "3.34.0"
  bot_api: "10.5"
  python: ">=3.11,<3.16"
  source: https://github.com/aiogram/aiogram
  documentation: https://docs.aiogram.dev/en/v3.34.0/api/methods/send_message_draft.html
  verified: "2026-12-18"
---

# Decide what should remain in the chat

Check the installed bot methods, target chat, topic and server capabilities first.
Don't infer draft support from the word “streaming”.

| Goal | Mechanism |
|---|---|
| Show activity only | `async with ChatActionSender.typing(bot=bot, chat_id=...)`. Send the result separately. |
| Preview private-chat output | Reuse a non-zero `draft_id` per generation with `send_message_draft`. It returns a boolean, not a message ID. The preview expires after 30 seconds; persist the final text with `send_message`. |
| Rich preview | Check `InputRichMessage` and `send_rich_message_draft` support. Persist with `send_rich_message`. Don't upload fresh media in a rich draft. |
| Maintain a visible status | Send once, remember the returned target and edit it. Don't edit a caption as text. |

## Control the writer

- Accumulate deltas, but replace snapshots. Coalesce edits, skip unchanged content and
  flush the last pending value on normal completion, even inside the pacing interval.
  Honour `TelegramRetryAfter` without replaying a completed final send.
- Use plain text with `parse_mode=None` for incomplete markup. Plan for empty input,
  overflow and generator failure. Split long results before committing partial output.
- On supported drafts, pass `can_stop=True` to `bot.send_message_draft` and register
  `@router.stopped_message_generation()` for `MessageGenerationStopped`. Include that
  update type in explicit subscriptions. Match bot, chat, thread and draft ID.
- For an ordinary message (e.g. a group), use an inline Stop callback. Check the
  requester owns the current job and answer the query. In both modes, stop the producer
  and prevent late writes. Don't flush a cancelled result from `finally`.

Check fast chunks, a rejected last edit and a late stop for the previous generation.

[Draft cancellation and coalesced edits](references/examples.md) ·
[Draft](https://docs.aiogram.dev/en/v3.34.0/api/methods/send_message_draft.html) ·
[Stop event](https://core.telegram.org/bots/api#messagegenerationstopped) ·
[Rich draft](https://docs.aiogram.dev/en/v3.34.0/api/methods/send_rich_message_draft.html) ·
[Chat actions](https://docs.aiogram.dev/en/v3.34.0/utils/chat_action.html)
