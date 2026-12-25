---
name: aiogram-errors
description: >
  Use when diagnosing aiogram 3 exceptions, failed sends or edits, TelegramBadRequest,
  403s, duplicate deliveries after timeouts or ErrorEvent handlers. For broadcast pacing or 429s,
  use aiogram-rate-limits.
metadata:
  aiogram: "3.34.0"
  bot_api: "10.5"
  python: ">=3.11,<3.16"
  source: https://github.com/aiogram/aiogram
  documentation: https://docs.aiogram.dev/en/v3.34.0/dispatcher/errors.html
  verified: "2026-12-18"
---

# What failed, and could Telegram have acted?

Catch the narrow exception from `aiogram.exceptions` where the operation can recover.
Check the failed method and target, not just a status code.

| Evidence | Response |
|---|---|
| `TelegramBadRequest` | Correct the payload, message kind, target or permissions. Only treat “message is not modified” as success for an edit whose desired state is already present. |
| `TelegramForbiddenError` | Stop retrying that chat. A 403 alone doesn't prove a user blocked the bot. |
| `TelegramNotFound` | Check the method, token and API server. A missing chat or message is a 400 such as “chat not found”. |
| `TelegramMigrateToChat` | Use `migrate_to_chat_id`; reconcile stored chat references before retrying. |
| `TelegramRetryAfter` | Honour `retry_after` in seconds. Bound retries of a known rejection. |
| `TelegramEntityTooLarge` | Change the input, not the delay. Check subclasses before catching a parent. |
| Timeout, network, decode or server failure | The write may have succeeded. Reconcile or report an unknown outcome; don't blindly repeat a send or purchase. |

## Shared reporting

`@router.error(ExceptionTypeFilter(...))` receives `ErrorEvent`. Register specific
handlers before broad ones. A handled exception doesn't automatically replay an update.
Don't assume `event.update.message` exists: even validation failures can arrive with
only an update ID. Don't answer a callback again if it was already acknowledged.

Record the exception class and safe context. Raw updates, request URLs, response
bodies and `.original` may contain private data. A failed notification must not obscure
the original error.

Inject a rejection and a lost response separately. Assert exact call counts and that
a failed follow-up never repeats an acknowledged action.

[Examples](references/examples.md) ·
[Error handlers](https://docs.aiogram.dev/en/v3.34.0/dispatcher/errors.html) ·
[Response classification](https://github.com/aiogram/aiogram/blob/v3.34.0/aiogram/client/session/base.py)
