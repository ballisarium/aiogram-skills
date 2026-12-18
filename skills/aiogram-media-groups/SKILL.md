---
name: aiogram-media-groups
description: >
  Use when sending Telegram albums with aiogram 3, or when a photo batch arrives as
  several messages, out of order or twice. Covers send_media_group, MediaGroupBuilder
  and media_group_id, not individual file transfer.
metadata:
  aiogram: "3.34.0"
  bot_api: "10.5"
  python: ">=3.11,<3.16"
  source: https://github.com/aiogram/aiogram
  documentation: https://docs.aiogram.dev/en/v3.34.0/utils/media_group.html
  verified: "2026-12-18"
---

# An outgoing album is one call; incoming items are separate updates

## Sending

- `send_media_group` takes **2–10** input media objects and returns a list of messages.
  Use the matching single send for one item. Split longer lists in order; don't leave
  a one-item album. A document album is all documents, an audio album all audio.
- Use `MediaGroupBuilder` and pass `media=album.build()`, not the builder.
  The shared caption goes on item one. Check the installed method union separately:
  3.34 accepts `InputMediaLivePhoto` even though the builder has no `add_live_photo`.
- There's no `reply_markup` parameter for an album. Send controls separately. Keep
  the returned message IDs; a failed follow-up doesn't mean the album failed.

## Receiving

Each item is a `Message`. Pass through items without `media_group_id`. For grouped
items, scope a bucket by bot, chat and group ID; include business context if relevant.
Deduplicate by message ID, order by that ID and inspect every caption and media kind.

There is no final-item signal. A quiet period is a heuristic, not proof of completeness.
Collect before per-item filters split the group. Sleeping inside an isolated FSM handler
can serialise arrivals and produce one “album” per item. Keep collection outside that
lock; don't turn off isolation. A process-local buffer cannot join items across replicas.

Test out-of-order items, duplicates, a late item and two chats sharing a group ID.
Decide what to do with partial groups before triggering side effects.

[Sending and single-process collection examples](references/examples.md) ·
[Builder](https://docs.aiogram.dev/en/v3.34.0/utils/media_group.html) ·
[Method](https://core.telegram.org/bots/api#sendmediagroup)
