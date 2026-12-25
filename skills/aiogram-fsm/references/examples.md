# aiogram FSM examples

Checked against aiogram 3.34.0. Nothing here needs a token; the Redis block only builds
objects and does not connect.

## A complete two-step form

This demo owns the whole key. It accepts two text messages and discards them on
completion. For a real submission, validate and save the values before clearing the
draft. The exit handler is scoped to this form so it cannot cancel another flow. For a form
that people fill in, with Back, corrections and a summary, start from the
[booking form](../../aiogram-bot-logic/references/forms.md), if installed.

```python
from aiogram import F, Router
from aiogram.filters import Command, StateFilter
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import Message

router = Router(name="form")


class Form(StatesGroup):
    a = State()
    b = State()


@router.message(Command("cancel"), StateFilter(Form))
async def cancel(message: Message, state: FSMContext) -> None:
    await state.clear()
    await message.answer("Cancelled.")


@router.message(Command("form"), StateFilter(None))
async def begin(message: Message, state: FSMContext) -> None:
    await state.clear()
    await state.set_state(Form.a)
    await message.answer("First value?")


@router.message(Form.a, F.text, ~F.text.startswith("/"))
async def got_a(message: Message, state: FSMContext) -> None:
    await state.update_data(a=message.text)
    await state.set_state(Form.b)
    await message.answer("Second value?")


@router.message(Form.b, F.text, ~F.text.startswith("/"))
async def got_b(message: Message, state: FSMContext) -> None:
    data = await state.get_data()
    if "a" not in data:
        await state.clear()
        await message.answer("This form expired. Send /form to restart.")
        return
    await state.clear()
    await message.answer("Both values received.")


@router.message(StateFilter(Form))
async def invalid(message: Message) -> None:
    await message.answer("Send text, or /cancel.")
```

## Recover users left in a renamed or removed state

After a deploy, an old state name may no longer match any handler. Limit recovery to
states known to be retired. Match them in a **filter**: returning early from a handler
would still consume the update. Include this router before any unconditional fallback.

```python
from aiogram import Router
from aiogram.filters import StateFilter
from aiogram.fsm.context import FSMContext
from aiogram.types import Message

recovery = Router(name="recovery")


@recovery.message(StateFilter("RetiredForm:input"))
async def unknown_state(message: Message, state: FSMContext) -> None:
    await state.clear()
    await message.answer("That conversation expired. Send /start to begin again.")
```

If the draft must survive, migrate its fields and state together instead of clearing it.

## Redis storage with expiry and shared locking

For projects using `aiogram[redis]`. The prefix and lifetimes are examples, not defaults.

```python
from datetime import timedelta

from aiogram import Dispatcher
from aiogram.fsm.storage.base import DefaultKeyBuilder
from aiogram.fsm.storage.redis import RedisStorage

storage = RedisStorage.from_url(
    "redis://localhost:6379/0",
    key_builder=DefaultKeyBuilder(prefix="shop", with_bot_id=True, with_destiny=True),
    state_ttl=timedelta(days=7),
    data_ttl=timedelta(days=7),
)
dispatcher = Dispatcher(storage=storage, events_isolation=storage.create_isolation())
```

- `state_ttl` and `data_ttl` expire abandoned dialogs; the two expire independently.
- `with_bot_id=True` keeps several bots in one database apart. `with_destiny=True` is required
  by Scenes history; without it the key builder raises `ValueError`.
- Changing key-builder options doesn't rename stored keys. The bot looks for new ones, so the
  affected dialogs start over and the old keys stay until they expire.
- `create_isolation()` returns a `RedisEventIsolation` sharing the connection and key builder,
  so replicas serialise updates per key. The lock expires after 60 seconds by default and
  isn't renewed: keep handlers shorter or pass `lock_kwargs={"timeout": ...}`. A shared lock
  does not make separate `MemoryStorage` instances agree: replicas need shared storage as well.
