# Command → button → callback

For aiogram 3.33+ with the experimental test toolkit, pytest and pytest-asyncio.
The `aiogram[test]` extra provides the pytest integration, not an async runner.
If plugin autoload is disabled, load `-p aiogram.test.plugin` for this run.
Use a real application factory in place of these demonstration handlers.

```python
import pytest

from aiogram import Dispatcher, F, Router
from aiogram.filters import Command
from aiogram.methods import AnswerCallbackQuery, EditMessageText, SendMessage
from aiogram.types import CallbackQuery, InlineKeyboardButton, InlineKeyboardMarkup, Message

@pytest.fixture
def bot_dispatcher():
    dp = Dispatcher()
    router = Router()

    @router.message(Command("menu"))
    async def menu(message: Message) -> None:
        button = InlineKeyboardButton(text="Show", callback_data="show")
        markup = InlineKeyboardMarkup(inline_keyboard=[[button]])
        await message.answer("Menu", reply_markup=markup)

    @router.callback_query(F.data == "show")
    async def show(query: CallbackQuery) -> None:
        if not isinstance(query.message, Message):
            await query.answer("Unavailable", show_alert=True)
            return
        await query.answer()
        await query.message.edit_text("Details")

    dp.include_router(router)
    return dp

@pytest.mark.asyncio
async def test_menu(bot_user, bot_chat, bot_env):
    await bot_user.send("/menu")
    original = bot_chat.messages[-1]
    assert original.text == "Menu"
    assert original.reply_markup is not None
    await bot_user.click("show")
    bot_env.assert_handled_by("show")
    assert bot_env.calls.count(SendMessage) == 1
    assert bot_env.calls.count(AnswerCallbackQuery) == 1
    assert bot_env.calls.count(EditMessageText) == 1
    edit = bot_env.calls.last(EditMessageText)
    assert (edit.chat_id, edit.message_id) == (bot_chat.id, original.message_id)
    assert bot_chat.messages[-1].text == "Details"
```

Use a normal pytest run for this example. Executing the file as a script only defines
the fixture and the test. For a miss, inspect `bot_env.last_route` before changing
filters. See [fixture and call log semantics](https://docs.aiogram.dev/en/v3.34.0/dispatcher/testing.html).
