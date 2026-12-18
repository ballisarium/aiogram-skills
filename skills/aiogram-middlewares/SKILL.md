---
name: aiogram-middlewares
description: >
  Use when an aiogram 3 handler is missing an argument, a filter cannot see a dependency,
  or adding BaseMiddleware, per-update resources, access checks or flags. Not HTTP middleware
  or outbound Bot API requests.
metadata:
  aiogram: "3.34.0"
  bot_api: "10.5"
  python: ">=3.11,<3.16"
  source: https://github.com/aiogram/aiogram
  documentation: https://docs.aiogram.dev/en/v3.34.0/dispatcher/middlewares.html
  verified: "2026-12-18"
---

# Find who provides the missing value

aiogram passes workflow data by **parameter name**, not type. Compare the producer's
key with the consumer's signature and check that both sit on the same event path.
`Dispatcher(config=config)` shares configuration; a middleware can add a per-update
`data["repository"]`. Don't overwrite framework keys such as `bot`, `state` or `handler`.

| Consumer | Registration | What it sees |
|---|---|---|
| All incoming updates | `dp.update.outer_middleware(mw)` | An `Update` envelope. A callback is in `event.callback_query`. |
| Message filters and handlers | `router.message.outer_middleware(mw)` | Each message reaching that router, before its root and handler filters. |
| A matched message handler | `router.message.middleware(mw)` | The selected handler and its flags. Too late to supply that handler's filters. |

Use the matching observer for callbacks. In `async def __call__(self, handler, event, data)`,
continue with `return await handler(event, data)`. Omitting it stops processing.
If rejecting a callback before its normal answer path, answer it here.

- One middleware instance can serve concurrent users. Keep per-update state in locals
  or `data`. Treat `data.get("event_from_user")` as optional.
- Read flags with `get_flag(data, "key")` in the matching inner middleware. A flag
  alone does not implement rate limiting or authorisation.
- Release scoped resources in `finally` and propagate failures, including cancellation.
  Rolling back a database doesn't undo a Telegram send.

Test both a match and a rejection through `feed_update` with a fake session. Assert
the filter saw its dependency and the resource closed on error.

[Injection, rollback, callback and flag examples](references/examples.md) ·
[Middleware](https://docs.aiogram.dev/en/v3.34.0/dispatcher/middlewares.html) ·
[Dependency injection](https://docs.aiogram.dev/en/v3.34.0/dispatcher/dependency_injection.html) ·
[Flags](https://docs.aiogram.dev/en/v3.34.0/dispatcher/flags.html)
