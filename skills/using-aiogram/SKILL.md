---
name: using-aiogram
description: >
  Use when building, reviewing or debugging a Python Telegram bot with aiogram 3, including
  startup, polling, API calls and 2.x migrations. Look for aiogram imports, Router or Dispatcher
  even if the prompt just says “the bot”. Not for Telethon or python-telegram-bot.
metadata:
  aiogram: "3.34.0"
  bot_api: "10.5"
  python: ">=3.11,<3.16"
  source: https://github.com/aiogram/aiogram
  documentation: https://docs.aiogram.dev/en/v3.34.0/
  verified: "2026-12-18"
---

# Build on the bot's actual aiogram version

Identify the framework in imports and dependencies. If another framework owns this bot,
do not translate it to aiogram. In a new project, state the framework choice. Preserve the
project's layout, delivery mode, configuration and language.

## Check the call before writing it

1. Find the bot's interpreter and dependency pin. With that interpreter run
   `tools/check-version.py` (path relative to **this file**), or inspect `aiogram.__version__` and
   `aiogram.__api_version__`. The metadata is a tested baseline, not a required upgrade.
   If imports fail, inspect the lockfile and matching [docs](https://docs.aiogram.dev/);
   state what you could not run.
2. Check the exact call site. `Bot.send_message`, `SendMessage` and `Message.answer`
   have different signatures. A model accepting an extra keyword does **not** mean
   [Telegram](https://core.telegram.org/bots/api) supports it. Inspect defaults, optional
   fields, chat restrictions and the actual return type before using the result.
3. Use 3.x registration: `Dispatcher()`, `Router()`, explicit filters and
   `dp.include_router(router)`. Don't mix in the 2.x executor, `message_handler`
   or filter keywords. On 3.7+ use `DefaultBotProperties` for bot-wide defaults.
4. Trace one update from delivery through routing and state to the outgoing method.
   Verify the intended response and a realistic non-match or failure offline. Never
   start delivery, discard pending updates or use live credentials to test a snippet.

Run only the relevant helper with the same Python, relative to this file:

| Question | Tool |
|---|---|
| Method arguments, result, deprecations | `tools/get-method.py sendMessage` |
| Object fields or a complete shortcut | `tools/get-type.py CallbackQuery` · `tools/get-type.py Message --shortcut answer` |
| Handler registration or predicate | `tools/get-router-api.py --observers` · `tools/get-filter.py Command` |
| Exception or implementation | `tools/get-exception.py TelegramRetryAfter` · `tools/search-source.py resolve_used_update_types` |

For trusted Markdown examples, `tools/validate-example.py --no-run FILE.md` checks
imports, attribute names and declared arguments without running handlers. It imports
modules and can't infer unpacked values. Test actual dispatch separately.

## Follow the symptom

Use only the relevant guide, if installed. A focused fix doesn't need the whole set.

| Task | Guide |
|---|---|
| Start, stop, polling or 2.x migration | [Lifecycle](references/core-guide.md) |
| Handler missed or unexpected | [Routing](../aiogram-routing/SKILL.md) · [filters](../aiogram-filters/SKILL.md) · [middleware and injection](../aiogram-middlewares/SKILL.md) |
| Multi-step input, back or cancel | [FSM](../aiogram-fsm/SKILL.md) · [Scenes](../aiogram-scenes/SKILL.md) |
| Menu, tap or broken text | [Keyboards](../aiogram-keyboards/SKILL.md) · [callback data](../aiogram-callback-data/SKILL.md) · [formatting](../aiogram-formatting/SKILL.md) |
| Attachments or progress | [Files](../aiogram-files/SKILL.md) · [albums](../aiogram-media-groups/SKILL.md) · [streaming](../aiogram-streaming/SKILL.md) |
| Missing updates, duplicates after timeouts or 429s | [Webhooks](../aiogram-webhooks/SKILL.md) · [errors](../aiogram-errors/SKILL.md) · [rate limits](../aiogram-rate-limits/SKILL.md) |
| Reproduce without Telegram | [Testing](../aiogram-testing/SKILL.md) |

See [recipes](references/recipes.md) for commands, deep links and menus,
[Telegram rules](references/telegram-quirks.md) for limits and permissions, and
[recovery](references/durable-operations.md) only for work that can outlive the handler.
