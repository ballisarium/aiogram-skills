# Small bot patterns

Each block stands alone. Include the relevant router once, ahead of broad fallbacks.

## Commands and encoded deep links

The visible Telegram command menu doesn't register handlers or grant permissions.
Match `/start` with arguments before the generic start. Pair `encode=True` with
`deep_link_encoded=True`; decoding twice corrupts valid data. Treat the result as
untrusted input, not proof of identity. Validate the decoded value: characters outside the
alphabet are skipped, so `/start YWJj!!!` arrives as `abc`. Before 3.32 some malformed links
raised an error in the filter.

```python
from aiogram import Bot, Router
from aiogram.filters import Command, CommandObject, CommandStart
from aiogram.types import Message
from aiogram.utils.deep_linking import create_start_link

router = Router()

async def make_link(bot: Bot, user_id: int) -> str:
    return await create_start_link(bot, payload=str(user_id), encode=True)

@router.message(CommandStart(deep_link=True, deep_link_encoded=True))
async def start_with_referral(message: Message, command: CommandObject) -> None:
    await message.answer(f"Invited by {command.args}", parse_mode=None)

@router.message(CommandStart())
async def start(message: Message) -> None:
    await message.answer("Welcome!")

@router.message(Command("say"))
async def say(message: Message, command: CommandObject) -> None:
    await message.answer(command.args or "Usage: /say <text>", parse_mode=None)
```

[Deep linking](https://docs.aiogram.dev/en/v3.34.0/utils/deep_linking.html) ·
[Command](https://docs.aiogram.dev/en/v3.34.0/dispatcher/filters/command.html)

## Page selection in one message

Read-only, chat-bound menu of one level. The handler answers the query itself and sends a
new menu if the old message can't be edited. For a private action verify the owner and
revision in application state first. Route retired payloads to a final fallback, not a broad
handler on a parent router. For nested menus, lists and Back start from the
[catalogue](../../aiogram-bot-logic/references/menus.md), if installed.

```python
from typing import Literal

from aiogram import Router
from aiogram.exceptions import TelegramBadRequest
from aiogram.filters import Command, StateFilter
from aiogram.filters.callback_data import CallbackData
from aiogram.types import CallbackQuery, Message
from aiogram.utils.keyboard import InlineKeyboardBuilder

router = Router()

class Menu(CallbackData, prefix="menu"):
    page: Literal["home", "settings", "about"]

def build_menu(active: str):
    builder = InlineKeyboardBuilder()
    for page in ("home", "settings", "about"):
        label = f"• {page}" if page == active else page
        builder.button(text=label, callback_data=Menu(page=page))
    return builder.adjust(3).as_markup()

@router.message(Command("menu"), StateFilter(None))
async def open_menu(message: Message) -> None:
    await message.answer("Menu", parse_mode=None, reply_markup=build_menu("home"))

@router.callback_query(Menu.filter())
async def switch_page(callback: CallbackQuery, callback_data: Menu) -> None:
    await callback.answer()
    page = callback_data.page
    text, markup = f"Menu — {page}", build_menu(page)
    if isinstance(callback.message, Message):
        try:
            await callback.message.edit_text(text, parse_mode=None, reply_markup=markup)
            return
        except TelegramBadRequest as exc:
            if "message is not modified" in exc.message.casefold():
                return
    if callback.message:  # deleted or too old to edit
        await callback.message.answer(text, parse_mode=None, reply_markup=markup)
```

## Restartable form

In this example the form owns the whole state for this key. A new `/register`
intentionally discards the old attempt. A different flow sharing that key would
need a narrower entry condition. Handle exit commands before free-form input. For Back,
corrections, a summary and a safe confirm start from the
[booking form](../../aiogram-bot-logic/references/forms.md), if installed.

```python
from aiogram import F, Router
from aiogram.filters import Command, StateFilter
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import Message

router = Router()

class Registration(StatesGroup):
    waiting_for_name = State()
    waiting_for_age = State()

@router.message(Command("register"))
async def start_registration(message: Message, state: FSMContext) -> None:
    await state.clear()
    await state.set_state(Registration.waiting_for_name)
    await message.answer("What is your name?")

@router.message(StateFilter(Registration), Command("cancel"))
async def cancel(message: Message, state: FSMContext) -> None:
    await state.clear()
    await message.answer("Cancelled.")

@router.message(Registration.waiting_for_name, F.text, ~F.text.startswith("/"))
async def got_name(message: Message, state: FSMContext) -> None:
    name = (message.text or "").strip()
    if not name:
        await message.answer("Please send a name.")
        return
    await state.update_data(name=name)
    await state.set_state(Registration.waiting_for_age)
    await message.answer("How old are you?")

@router.message(Registration.waiting_for_age, F.text.regexp(r"^[0-9]{1,3}$"))
async def finish(message: Message, state: FSMContext) -> None:
    answers = await state.update_data(age=int(message.text or "0"))
    await state.clear()
    if "name" not in answers:
        await message.answer("Please restart with /register.")
        return
    await message.answer(f"{answers['name']}, age {answers['age']}", parse_mode=None)

@router.message(StateFilter(Registration))
async def retry(message: Message, state: FSMContext) -> None:
    if await state.get_state() == Registration.waiting_for_age.state:
        await message.answer("Send a number or /cancel.")
    else:
        await message.answer("Send a name or /cancel.")
```

## When a button opens a Mini App

Verify the raw `initData` on the server with `aiogram.utils.web_app.safe_parse_webapp_init_data`
using the correct bot's configuration. Reject invalid signatures, check `auth_date` against
the application's freshness policy and require the fields the action uses. Don't trust
`initDataUnsafe` or treat an authenticated user as automatically authorised.

[Telegram validation](https://core.telegram.org/bots/webapps#validating-data-received-via-the-mini-app) ·
[aiogram implementation](https://github.com/aiogram/aiogram/blob/v3.34.0/aiogram/utils/web_app.py)
