# aiohttp: separate local wiring from remote registration

The application factory makes **no** Bot API call. Supply a dispatcher with routers
already attached. This example owns a single bot session: run the dispatcher's shutdown
hooks before the request handler closes the session. The same secret must reach the
server and the registration call through the project's configuration.

```python
import re

from aiohttp import web
from aiogram import Bot, Dispatcher
from aiogram.webhook.aiohttp_server import SimpleRequestHandler, setup_application

def check_secret(secret: str) -> None:
    if not re.fullmatch(r"[A-Za-z0-9_-]{1,256}", secret):
        raise ValueError("invalid webhook secret")

def build_app(bot: Bot, dispatcher: Dispatcher, secret: str) -> web.Application:
    check_secret(secret)
    app = web.Application()
    setup_application(app, dispatcher, bot=bot)
    SimpleRequestHandler(
        dispatcher=dispatcher, bot=bot, secret_token=secret, handle_in_background=False
    ).register(app, path="/telegram")
    return app

async def switch_to_webhook(bot: Bot, dispatcher: Dispatcher, url: str, secret: str) -> None:
    """Deployment step only, after stopping polling and making the route reachable."""
    check_secret(secret)
    await bot.set_webhook(
        url=url,
        secret_token=secret,
        allowed_updates=dispatcher.resolve_used_update_types(),
        max_connections=40,
        drop_pending_updates=False,
    )
```

The URL must be the public endpoint including the route. This example assumes all
desired events have handlers. Telegram reuses the previous update list when omitted;
an empty list means Telegram's default set, not “none”. For a deliberate return to
polling, remove the remote webhook first without discarding pending updates.
