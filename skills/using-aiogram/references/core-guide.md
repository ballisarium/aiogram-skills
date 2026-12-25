# Starting, stopping and migrating an aiogram bot

## Minimal polling bot

Use this shape for a new, single-token bot. In an existing app, add the handler to
its router and keep its existing startup path. The factory can be called again in
tests. Importing the module neither reads credentials nor starts a poller.

```python
import asyncio
import os

from aiogram import Bot, Dispatcher, Router
from aiogram.filters import CommandStart
from aiogram.types import Message

def make_dispatcher() -> Dispatcher:
    router = Router()

    @router.message(CommandStart())
    async def start(message: Message) -> None:
        await message.answer("Hello!", parse_mode=None)

    dp = Dispatcher()
    dp.include_router(router)
    return dp

async def main() -> None:
    dp = make_dispatcher()
    async with Bot(token=os.environ["BOT_TOKEN"]) as bot:
        await dp.start_polling(bot, close_bot_session=False)

if __name__ == "__main__":
    asyncio.run(main())
```

A new project also needs `requirements.txt` with the installed release, such as
`aiogram==3.34.0`, and a `.gitignore` with `.venv/`, `.env` and local data files. Tell the
owner to get a token from [@BotFather](https://t.me/BotFather) and to put it in the environment:

```sh
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
BOT_TOKEN=... .venv/bin/python bot.py
```

In PowerShell the interpreter is `.venv\Scripts\python`, and the token is set with
`$env:BOT_TOKEN = "..."`.

The context manager owns the session here. Otherwise `start_polling` closes it by
default. Inside a running event loop, await the async entry point; don't nest
`asyncio.run` or `run_polling`.

## Before changing delivery

- One poller per token. Don't run it against an active webhook. Register routers
  before starting. By default polling derives `allowed_updates` from registered
  handlers. Include extra update types explicitly if middleware alone needs them.
- Use dispatcher startup/shutdown hooks for resources that follow the bot lifecycle.
  Do not block the loop with synchronous network, encoding or rendering work.
- An update may be confirmed before its handler finishes. From 3.32,
  `tasks_shutdown_timeout` can give polling's outstanding handler tasks time to
  finish; the default does not wait. It doesn't manage tasks the application creates.
  Stop or drain those before closing the clients they use.
- For restart-sensitive operations see [recovery](durable-operations.md). Don't
  introduce queues or storage solely to implement a stateless handler.

[Long polling](https://docs.aiogram.dev/en/v3.34.0/dispatcher/long_polling.html) ·
[Dispatcher](https://docs.aiogram.dev/en/v3.34.0/dispatcher/dispatcher.html)

## Check the exact API

Run the relevant helper with the Python that imports the bot's dependencies. Paths
below are relative to the directory containing the main `SKILL.md`, not the bot.

```sh
python tools/check-version.py --json
python tools/get-method.py send_message --json
python tools/get-type.py Message --shortcut answer
python tools/get-router-api.py --observer callback_query
python tools/get-filter.py CommandStart
python tools/get-exception.py TelegramRetryAfter
python tools/search-source.py resolve_used_update_types --in dispatcher
```

A version mismatch means **inspect the difference**. Example: in 3.34,
`SendMessage.chat_id` has a model default, but `bot.send_message` still requires
the argument and an ordinary send needs a destination. `request_timeout` belongs to
the bot call, not the Telegram payload. A shortcut may supply destination fields:
inspect the actual shortcut rather than copying the method object's arguments.

A shortcut like `message.answer(...)` builds a `SendMessage` method, not the delivered
`Message`. Await the bound shortcut, `bot.send_message(...)` or `bot(method)` for the
result. Returning a method from a handler relies on the surrounding
delivery adapter; `feed_update` itself returns the handler result. Reconstructed
models may have no bot bound. Pass the intended bot explicitly rather than trusting
a global or assuming which bot received an update.

## Migrating from 2.x

First check whether the user requested migration or just a fix. Preserve the
current runtime for a fix. For migration, compare behaviour, not just imports:

| Old assumption | 3.x approach |
|---|---|
| The executor owns the bot | Build `Dispatcher()` without a bot; pass the bot to the chosen delivery method. |
| Registration keywords imply filters | Use `router.message(Command("start"))` and explicit predicates such as `F.photo`. A bare message handler can consume non-text and in-state input. |
| No state argument means idle | Use `StateFilter(None)` for idle only. Recheck cancellation and fallback order. |
| Globals supply the bot and context | Inject dependencies by name. Use `aiogram.fsm.context.FSMContext` and await its methods. |
| Keyboards mutate in place | Construct rows or use a keyboard builder and `as_markup()`. |
| Positional API calls keep their meaning | Prefer named arguments; compare signatures on the exact release. |
| Default parsing is a direct Bot argument | For 3.7+, use `Bot(token=token, default=DefaultBotProperties(parse_mode=ParseMode.HTML))` only if the app wants global HTML. |
| Redis keys and state names carry over | Compare actual keys, serialisation and strategy first. Decide how to resume old flows without clearing storage. |

Do not translate a former skip-updates flag into an unconditional deletion of pending
updates. Exercise one real route, a competing route and a previously stored state
before switching delivery.

[Migration guide](https://docs.aiogram.dev/en/v3.34.0/migration_2_to_3.html) ·
[Defaults](https://docs.aiogram.dev/en/v3.34.0/api/defaults.html) ·
[Version changes](https://docs.aiogram.dev/en/v3.34.0/changelog.html)
