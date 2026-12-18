---
name: aiogram-webhooks
description: >
  Use when receiving Telegram updates over HTTP in aiogram 3, configuring aiohttp
  SimpleRequestHandler or setWebhook, diagnosing missing or duplicate deliveries,
  secret-header failures or a polling conflict. Not outgoing API calls.
metadata:
  aiogram: "3.34.0"
  bot_api: "10.5"
  python: ">=3.11,<3.16"
  source: https://github.com/aiogram/aiogram
  documentation: https://docs.aiogram.dev/en/v3.34.0/dispatcher/webhook.html
  verified: "2026-12-18"
---

# Trace one update from Telegram to the dispatcher

1. **Delivery mode.** A webhook and `getUpdates` cannot share a token. Check the
   existing deployment, including stray pollers. If available, inspect redacted
   `get_webhook_info()` results: configured URL, pending count, last error and
   `allowed_updates`. Don't switch modes, drop the backlog or register a live URL
   as a debugging step.
2. **HTTP boundary.** Match the public HTTPS path, proxy rewrite and POST route.
   Verify `X-Telegram-Bot-Api-Secret-Token` against a configured non-empty secret
   before dispatch. Keep bot tokens out of paths and logs. Don't trust arbitrary
   forwarded IP headers. For several bots bind each trusted route to its own
   bot and secret.
3. **Application.** Include routers before deriving update types. Add event types used
   only by middleware explicitly. With aiohttp, register `SimpleRequestHandler` and
   `setup_application`. For a custom adapter authenticate first, then feed the update
   once; inspect the installed dispatcher API for returning a method as the response.
4. **Acknowledgement.** `SimpleRequestHandler` defaults to background handling.
   An HTTP success can precede completion. Even foreground handling can time out into
   background work. Deduplicate redeliveries by bot and `update_id`; if acceptance must
   survive a crash, persist it before responding. A method returned as a webhook reply
   gives no API result to inspect.

Check a valid request, missing/wrong secret and a replay locally. Verify which handlers
ran, not only the response code.

[aiohttp wiring](references/examples.md) ·
[aiogram webhook](https://docs.aiogram.dev/en/v3.34.0/dispatcher/webhook.html) ·
[Telegram setWebhook](https://core.telegram.org/bots/api#setwebhook)
