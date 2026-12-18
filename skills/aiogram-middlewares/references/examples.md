# aiogram middleware examples

Runnable against aiogram 3.34.0 without a token or network. `Repository`, `Config` and
`UnitOfWork` are application stubs, not aiogram APIs.

## Inject a dependency that filters can also see

Registered as an **outer** middleware on `dispatcher.update`, so `repository` exists before
any router-level or handler filter runs.

```python
from typing import Any

from aiogram import BaseMiddleware, Dispatcher, Router
from aiogram.types import Message, TelegramObject


class Config:
    admin_ids: frozenset[int] = frozenset({1})


class Repository:
    async def is_banned(self, user_id: int) -> bool:
        return False


class RepositoryMiddleware(BaseMiddleware):
    async def __call__(self, handler: Any, event: TelegramObject, data: dict[str, Any]) -> Any:
        data["repository"] = Repository()  # per update; never stored on self
        return await handler(event, data)


router = Router(name="di")


@router.message()
async def count_admins(message: Message, config: Config, repository: Repository) -> None:
    if message.from_user is None or await repository.is_banned(message.from_user.id):
        return
    await message.answer(f"{len(config.admin_ids)} admins")


dispatcher = Dispatcher(config=Config())  # process-wide value
dispatcher.update.outer_middleware(RepositoryMiddleware())
dispatcher.include_router(router)
```

## Unit of work: commit, roll back, always close

```python
from typing import Any

from aiogram import BaseMiddleware
from aiogram.types import TelegramObject


class UnitOfWork:
    async def commit(self) -> None: ...
    async def rollback(self) -> None: ...
    async def close(self) -> None: ...


class UnitOfWorkMiddleware(BaseMiddleware):
    async def __call__(self, handler: Any, event: TelegramObject, data: dict[str, Any]) -> Any:
        uow = UnitOfWork()
        data["uow"] = uow
        try:
            result = await handler(event, data)
            await uow.commit()
        except BaseException:  # roll back on cancellation too, then propagate
            await uow.rollback()
            raise
        else:
            return result
        finally:
            await uow.close()
```

A handler that refuses the request and returns normally still reaches `commit()`. Decide
that contract explicitly.

## Drop an update, but answer the callback

On `dispatcher.update` the event is an `Update`. Use `event_from_user` when present.
This example blocks listed users, not anonymous senders. A privileged action must
separately require an identified, authorised actor.

```python
from typing import Any

from aiogram import BaseMiddleware, Dispatcher
from aiogram.types import CallbackQuery, TelegramObject, Update


class BanList(BaseMiddleware):
    def __init__(self, banned: frozenset[int]) -> None:
        self.banned = banned

    async def __call__(self, handler: Any, event: TelegramObject, data: dict[str, Any]) -> Any:
        user = data.get("event_from_user")
        if user is not None and user.id in self.banned:
            callback = event.callback_query if isinstance(event, Update) else event
            if isinstance(callback, CallbackQuery):
                await callback.answer("You are blocked.", show_alert=True)
            return None  # handler not called: the update stops here
        return await handler(event, data)


dispatcher = Dispatcher()
dispatcher.update.outer_middleware(BanList(frozenset({999})))
```

## Read a handler flag

Read the selected handler's flag in an **inner** middleware. This flag supplies a
label; it doesn't create any built-in behaviour.

```python
from typing import Any

from aiogram import BaseMiddleware, Router, flags
from aiogram.dispatcher.flags import get_flag
from aiogram.types import Message, TelegramObject

router = Router(name="flags")


class LabelMiddleware(BaseMiddleware):
    async def __call__(self, handler: Any, event: TelegramObject, data: dict[str, Any]) -> Any:
        data["section"] = get_flag(data, "section", default="Home")
        return await handler(event, data)


@router.message()
@flags.section("Settings")
async def show_section(message: Message, section: str) -> None:
    await message.answer(section, parse_mode=None)


router.message.middleware(LabelMiddleware())
```
