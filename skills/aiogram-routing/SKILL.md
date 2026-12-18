---
name: aiogram-routing
description: >
  Use when an aiogram 3 bot ignores messages, the wrong handler fires, a router is
  already attached or an update type is missing. Check Router, Dispatcher, include_router
  order and allowed_updates. For predicate syntax use aiogram-filters.
metadata:
  aiogram: "3.34.0"
  bot_api: "10.5"
  python: ">=3.11,<3.16"
  source: https://github.com/aiogram/aiogram
  documentation: https://docs.aiogram.dev/en/v3.34.0/dispatcher/router.html
  verified: "2026-12-18"
---

# Locate the first place an update disappears

Separate **not delivered** from **not handled**. Feed a representative update through
the assembled dispatcher offline. If it works there, inspect delivery, not just filters.

## Routing

1. Match the actual observer. `message`, `edited_message`, `channel_post`,
   `business_message` and `callback_query` are separate. Use `@router.message(...)`,
   not a 2.x `message_handler` decorator.
2. Follow `include_router` from the dispatcher. Each router has one parent; create
   fresh routers when building multiple dispatchers. A router's outer middleware
   or root filter can exclude its entire subtree for that event.
   Don't rely on `dp.update.filter(...)` for access control on releases before
   [3.33](https://docs.aiogram.dev/en/v3.34.0/changelog.html). Test a denied update.
3. Trace registration order. Each router tries **its own** handlers first, then
   children in inclusion order, depth first. The first match normally wins; returning
   `None` still consumes the event. Put broad fallbacks in a router included last,
   not on the parent. A missing state filter means any state.
4. Prefer a narrower filter to rejecting in the handler. When a matched handler
   genuinely must decline, `raise SkipHandler` from `aiogram.dispatcher.event.bases`
   allows later candidates to run.

## Delivery

On the installed version compare `dp.resolve_used_update_types()` after registration
with the actual subscription. Polling derives the list by default. For `set_webhook`,
omitting it can retain a previous selection. Include middleware-only types explicitly.
`error` is internal, not a Telegram update. Check privacy mode and admin rights,
especially for `chat_member` and reactions.

[Offline routing probe](references/examples.md) ·
[Router](https://docs.aiogram.dev/en/v3.34.0/dispatcher/router.html) ·
[Dispatcher](https://docs.aiogram.dev/en/v3.34.0/dispatcher/dispatcher.html) ·
[Telegram updates](https://core.telegram.org/bots/api#update)
