# aiogram scenes example

For aiogram 3.34.0. This signup flow owns its FSM key and accepts entry only when idle.
Run the block as a script. The offline check replaces outbound requests; the example
uses a fresh registry and router per dispatcher.

<!-- example: main -->
```python
import asyncio
from datetime import datetime, timezone
from unittest.mock import AsyncMock, patch

from aiogram import Bot, Dispatcher, F, Router
from aiogram.filters import Command, StateFilter
from aiogram.fsm.context import FSMContext
from aiogram.fsm.scene import After, Scene, SceneRegistry, ScenesManager, on
from aiogram.types import CallbackQuery, Chat, Message, Update, User


class NameScene(Scene, state="signup:name"):
    @on.message.enter()
    async def ask(self, message: Message) -> None:
        await message.answer("What is your name?")

    @on.callback_query.enter()  # entry from a button needs its own hook
    async def ask_from_button(self, callback: CallbackQuery) -> None:
        if isinstance(callback.message, Message):
            await callback.message.answer("What is your name?")

    @on.message(F.text, ~F.text.startswith("/"))
    async def got_name(self, message: Message) -> None:
        await self.wizard.update_data(name=message.text)
        await self.wizard.goto(AgeScene)

    @on.message()
    async def not_text(self, message: Message) -> None:
        await message.answer("Please send your name as text.")


class AgeScene(Scene, state="signup:age"):
    @on.message.enter()
    async def ask(self, message: Message) -> None:
        await message.answer("How old are you? Send /back to change the name.")

    @on.message(Command("back"), after=After.back())
    async def back(self, message: Message) -> None:
        """After.back() restores NameScene with the data saved when it was left."""

    @on.message(F.text.regexp(r"^\d{1,3}$"))
    async def got_age(self, message: Message) -> None:
        data = await self.wizard.update_data(age=int(message.text or "0"))
        await message.answer(f"Saved: {data['name']}, {data['age']}", parse_mode=None)
        await self.wizard.clear_data()  # exit() alone keeps the data
        await self.wizard.exit()

    @on.message()
    async def bad_age(self, message: Message) -> None:
        await message.answer("Send a number.")  # no retake(): just repeat the prompt


async def stop_signup(message: Message, scenes: ScenesManager, state: FSMContext) -> None:
    await scenes.close()  # exit hooks, state and history
    await state.clear()  # collected data
    await message.answer("Stopped.")


async def signup_button(
    callback: CallbackQuery, scenes: ScenesManager, raw_state: str | None
) -> None:
    if not isinstance(callback.message, Message) or raw_state is not None:
        await callback.answer("Signup unavailable.", show_alert=True)
        return
    await callback.answer()  # acknowledge before the transition
    await scenes.enter(NameScene)


def make_router() -> Router:
    router = Router(name="signup")
    registry = SceneRegistry(router)
    registry.add(NameScene, AgeScene)
    router.message.register(NameScene.as_handler(), Command("signup"), StateFilter(None))
    router.message.register(stop_signup, Command("stop"), StateFilter("signup:name", "signup:age"))
    router.callback_query.register(signup_button, F.data == "signup")
    return router


async def check() -> None:
    dispatcher = Dispatcher()
    dispatcher.include_router(make_router())
    bot = Bot("123456:TEST")
    user, chat = User(id=1, is_bot=False, first_name="Test"), Chat(id=1, type="private")
    state = dispatcher.fsm.get_context(bot=bot, chat_id=chat.id, user_id=user.id)

    def message(text: str) -> Message:
        now = datetime.now(timezone.utc)
        return Message(message_id=1, date=now, chat=chat, from_user=user, text=text)

    async def send(text: str) -> tuple[str | None, dict[str, object]]:
        await dispatcher.feed_update(bot, Update(update_id=1, message=message(text)))
        return await state.get_state(), await state.get_data()

    with patch.object(bot.session, "make_request", AsyncMock(return_value=True)) as request:
        assert await send("/signup") == ("signup:name", {})
        assert await send("Ann") == ("signup:age", {"name": "Ann"})
        assert await send("old") == ("signup:age", {"name": "Ann"})
        assert await send("/back") == ("signup:name", {"name": "Ann"})
        assert await send("Bob") == ("signup:age", {"name": "Bob"})
        assert await send("30") == (None, {})

        request.reset_mock()
        button = CallbackQuery(
            id="q", from_user=user, chat_instance="c", data="signup", message=message("menu")
        )
        await dispatcher.feed_update(bot, Update(update_id=2, callback_query=button))
        assert await state.get_state() == "signup:name"
        assert request.await_count == 2  # the acknowledgement and the prompt
        assert await send("/stop") == (None, {})
    await bot.session.close()
    await dispatcher.emit_shutdown()


if __name__ == "__main__":
    asyncio.run(check())
```
