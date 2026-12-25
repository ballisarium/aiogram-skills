"""Use the bot logic examples the way people do, through a real dispatcher."""

from __future__ import annotations

import asyncio
import importlib.util
import itertools
import re
import threading
from collections.abc import Iterator
from datetime import datetime, timedelta
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest
from _offline import FAKE_TOKEN, Telegram
from aiogram import Bot, Dispatcher, F, Router
from aiogram.client.default import DefaultBotProperties
from aiogram.exceptions import TelegramBadRequest
from aiogram.fsm.storage.memory import DisabledEventIsolation
from aiogram.methods import AnswerCallbackQuery
from aiogram.types import (
    CallbackQuery,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    Message,
    Update,
)

SKILL = Path(__file__).parents[1] / "skills" / "aiogram-bot-logic"


def load(document: str, folder: Path, block: int = 0) -> ModuleType:
    """Import a Python block of a reference as a module."""
    text = (SKILL / "references" / document).read_text("utf-8")
    path = folder / "example.py"
    path.write_text(re.findall(r"```python\n(.*?)```", text, re.S)[block], "utf-8")
    spec = importlib.util.spec_from_file_location("example", path)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class Person:
    """Someone who can only press the buttons the bot has shown them."""

    updates = itertools.count(1)

    def __init__(
        self, router: Router | Dispatcher, bot: Bot | None = None, number: int = 1
    ) -> None:
        self.bot = bot or Bot(FAKE_TOKEN, session=Telegram())
        self.dispatcher = router if isinstance(router, Dispatcher) else Dispatcher()
        if self.dispatcher is not router:
            self.dispatcher.include_router(router)
        self.telegram: Any = self.bot.session
        self.user: dict[str, Any] = {"id": number, "is_bot": False, "first_name": "Anna"}

    @property
    def received(self) -> list[dict[str, Any]]:
        """What the bot has in the chat now, the oldest message first."""
        chat = self.telegram.chats[self.user["id"]].values()
        return [message for message in chat if message["from"]["is_bot"]]

    @property
    def last(self) -> dict[str, Any]:
        return self.received[-1]

    @property
    def text(self) -> str:
        return str(self.last["text"])

    def labels(self, message: dict[str, Any] | None = None) -> list[str]:
        rows = (message or self.last)["reply_markup"]["inline_keyboard"]
        return [button["text"] for row in rows for button in row]

    async def feed(self, **content: Any) -> None:
        update = {"update_id": next(self.updates), **content}
        update = Update.model_validate(update, context={"bot": self.bot})
        await self.dispatcher.feed_update(self.bot, update)

    async def send(self, text: str = "", **content: Any) -> None:
        content = {"text": text} if text else content
        await self.feed(message=self.telegram.post(self.user["id"], content, self.user))

    async def tap(self, *labels: str, on: dict[str, Any] | None = None) -> None:
        """Press buttons one after another, on the newest message or on an older one."""
        for label in labels:
            message = on or self.last
            rows = message["reply_markup"]["inline_keyboard"]
            data = {button["text"]: button["callback_data"] for row in rows for button in row}
            query = {"id": str(next(self.updates)), "from": self.user, "chat_instance": "test"}
            await self.feed(callback_query={**query, "message": message, "data": data[label]})


@pytest.fixture
def shop(tmp_path: Path) -> tuple[Person, ModuleType]:
    module = load("menus.md", tmp_path)
    return Person(module.router), module


class Clock(datetime):
    """Noon on a certain day, so that a test cannot run into midnight."""

    today = datetime(2030, 5, 14, 12)

    @classmethod
    def now(cls, tz: Any = None) -> datetime:
        return cls.today


@pytest.fixture
def barber(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[tuple[Person, ModuleType]]:
    monkeypatch.chdir(tmp_path)  # the example keeps its database in the current folder
    module = load("forms.md", tmp_path)
    monkeypatch.setattr(module, "datetime", Clock)
    dispatcher = module.make_dispatcher()
    dispatcher.fsm.events_isolation = DisabledEventIsolation()  # nothing is lost without it, too
    yield Person(dispatcher), module
    module.db.close()


async def fill(person: Person, *buttons: str, name: str = "Anna") -> dict[str, Any]:
    """Go through the form and return the message with the summary."""
    await person.send("/start")
    await person.tap("Book a visit", *buttons)
    await person.send(name)
    assert "Is that right?" in person.text
    return person.last


def bookings(module: ModuleType) -> list[tuple[Any, ...]]:
    return list(module.db.execute("select person, service, time, name from bookings"))


def told(anna: Person, module: ModuleType) -> list[str]:
    """What the owner of the barbershop has received."""
    return [message["text"] for message in anna.telegram.chats[module.OWNER].values()]


async def test_back_returns_to_the_same_page_from_every_door(shop: Any) -> None:
    anna, _ = shop
    await anna.send("/start")
    await anna.tap("Catalogue", "Green tea", "Next", "Genmaicha", "Back")
    assert anna.text == "Green tea, page 2 of 2"
    await anna.tap("Back", "Back")
    assert anna.text == "Tea shop"
    assert "Back" not in anna.labels()
    await anna.tap("New teas", "Keemun", "Back")
    assert anna.text == "New teas"
    await anna.send("/start tea_4")
    await anna.tap("Back")
    assert anna.text == "Green tea, page 2 of 2"
    await anna.tap("Genmaicha", "Menu", "New teas", "Back")  # no trace of the old section
    assert anna.text == "Tea shop"


async def test_a_shorter_list_and_old_buttons_still_lead_somewhere(shop: Any) -> None:
    anna, module = shop
    await anna.send("/start")
    await anna.tap("Catalogue", "Green tea", "Next")
    second_page = anna.last
    del module.TEAS[4]
    await anna.tap("Genmaicha", on=second_page)
    assert anna.text == "This tea is no longer sold.\n\nGreen tea"
    assert anna.labels() == ["Sencha", "Longjing", "Gunpowder", "Back"]
    await anna.tap("Back", "Herbal tea")
    assert "Nothing here today" in anna.text
    assert anna.labels() == ["Back"]
    await anna.feed(
        callback_query={
            "id": "old",
            "from": anna.user,
            "chat_instance": "test",
            "message": {**second_page, "date": 0},
            "data": "a menu from last year",
        }
    )
    assert anna.text == "The menu has changed since then.\n\nTea shop"


async def test_two_open_menus_do_not_disturb_each_other(shop: Any) -> None:
    anna, _ = shop
    await anna.send("/start")
    first = anna.last
    await anna.tap("Catalogue", "Green tea")
    await anna.send("/start")
    await anna.tap("New teas")
    chat = anna.telegram.chats[1]
    await anna.tap("Next", on=chat[first["message_id"]])
    assert chat[first["message_id"]]["text"] == "Green tea, page 2 of 2"
    assert anna.text == "New teas"


async def test_a_message_that_answers_nothing_still_gets_a_reply(shop: Any, barber: Any) -> None:
    anna, _ = shop
    await anna.send("Are you open today?")
    assert anna.labels() == ["Catalogue", "New teas"]
    boris, _ = barber
    await boris.send("Are you open today?")
    assert boris.labels() == ["Book a visit"]


async def test_mistakes_and_corrections_keep_the_other_answers(barber: Any) -> None:
    anna, module = barber
    await anna.send("/start")
    await anna.tap("Book a visit", "Haircut", "12:00")
    await anna.send(
        sticker={
            "file_id": "s",
            "file_unique_id": "s",
            "width": 1,
            "height": 1,
            "type": "regular",
            "is_animated": False,
            "is_video": False,
        }
    )
    assert anna.text == "I need your name as text.\n\nYour name? For example, Anna."
    await anna.send("/help")
    assert anna.text.endswith("Your name? For example, Anna.")
    await anna.send("A")
    assert "2 to 60 characters" in anna.text
    await anna.send("  Anna   Lee ")
    assert "Haircut" in anna.text and "12:00" in anna.text and "Name: Anna Lee" in anna.text

    await anna.tap("Change service", "Back")
    assert "12:00" in anna.text  # nothing was changed yet
    await anna.tap("Change service", "Beard trim")
    assert anna.text == "What time tomorrow?"  # the old time does not fit the new service
    await anna.tap("11:00")
    assert "Beard trim" in anna.text and "Name: Anna Lee" in anna.text
    await anna.tap("Change name")
    await anna.send("Ann")
    await anna.tap("Book it")
    assert [(service, name) for _, service, _, name in bookings(module)] == [("beard", "Ann")]


@pytest.mark.parametrize("step", ["service", "time", "name", "check"])
async def test_cancel_works_at_every_step(barber: Any, step: str) -> None:
    anna, module = barber
    await anna.send("/start")
    await anna.tap("Book a visit", "Beard trim", "11:00")
    await anna.send("Anna")
    await anna.tap("Book it", "My visits", "Book a visit")
    saved = bookings(module)
    if step != "service":
        await anna.tap("Haircut")
    if step in ("name", "check"):
        await anna.tap("10:00")
    if step == "check":
        await anna.send("Anna")
        assert "Is that right?" in anna.text
    form = anna.last
    await anna.tap("Cancel")
    assert "nothing was booked" in anna.text
    await anna.tap("Book a visit")
    await anna.tap("Cancel", on=form)  # the old form's button leaves the new form alone
    await anna.send("/start")
    assert anna.labels() == ["Continue booking"]
    assert bookings(module) == saved


async def test_a_name_and_a_command_sent_together_do_not_mix(barber: Any) -> None:
    _, module = barber
    anna = Person(module.make_dispatcher())  # another one, now with the isolation
    await anna.send("/start")
    await anna.tap("Book a visit", "Haircut", "10:00")
    await asyncio.gather(anna.send("Anna"), anna.send("/cancel"))
    assert anna.text.startswith(module.CLOSED)
    assert anna.labels() == ["Book a visit"]
    await anna.tap("Book a visit")
    assert anna.text == "What shall we do?"


async def test_an_old_button_does_not_leave_a_question_open(barber: Any) -> None:
    anna, _ = barber
    await anna.send("/start")
    await anna.tap("Book a visit")
    old = anna.last
    await anna.tap("Cancel", "Book a visit", "Haircut", "10:00")
    await anna.tap("Cancel", on=old)
    assert anna.labels(old) and anna.labels() == ["Continue booking"]
    await anna.send("Are you open on Sunday?")
    await anna.tap("Continue booking")
    assert anna.text == "Your name? For example, Anna."  # the question was not taken for a name


async def test_confirming_twice_books_once(barber: Any) -> None:
    anna, module = barber
    summary = await fill(anna, "Haircut", "10:00")
    await asyncio.gather(anna.tap("Book it", on=summary), anna.tap("Book it", on=summary))
    receipt = anna.text
    assert receipt.startswith("Booked: Haircut")
    await anna.tap("Book it", on=summary)
    assert anna.text == receipt
    assert len(bookings(module)) == 1
    assert told(anna, module) == [receipt]


@pytest.mark.parametrize("button", ["Book it", "Change time", "Cancel"])
async def test_a_lost_reply_does_not_lose_or_repeat_the_booking(barber: Any, button: str) -> None:
    anna, module = barber
    summary = await fill(anna, "Haircut", "10:00")
    anna.telegram.lose_reply = lambda chat: chat == anna.user["id"]
    with pytest.raises(Exception, match="the reply was lost"):
        await anna.tap("Book it", on=summary)
    anna.telegram.lose_reply = lambda chat: False
    await anna.tap(button, on=summary)  # they still see the summary and press something
    assert anna.text == "Booked: Haircut, 15 May at 10:00, Anna."
    assert len(bookings(module)) == 1
    assert told(anna, module) == [anna.text]


async def test_a_booking_being_saved_does_not_touch_the_next_form(
    barber: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    anna, module = barber
    summary = await fill(anna, "Haircut", "10:00")
    telling, may_finish, send = asyncio.Event(), asyncio.Event(), Bot.send_message

    async def slowly(bot: Bot, chat_id: int, *args: Any, **kwargs: Any) -> Any:
        telling.set()
        await may_finish.wait()
        return await send(bot, chat_id, *args, **kwargs)

    monkeypatch.setattr(Bot, "send_message", slowly)
    confirming = asyncio.create_task(anna.tap("Book it", on=summary))
    await telling.wait()
    await anna.tap("Cancel", on=summary)  # too late, the visit is booked
    assert anna.text.startswith("Booked: Haircut")
    await anna.send("/start")
    await anna.tap("Book a visit", "Haircut", "12:00")
    may_finish.set()
    await confirming
    await anna.send("Ann")
    await anna.tap("Book it")
    assert [time for _, _, time, _ in bookings(module)] == ["2030-05-15T10:00", "2030-05-15T12:00"]


async def test_a_summary_left_open_for_days_is_checked_again(barber: Any) -> None:
    anna, module = barber
    await fill(anna, "Haircut", "10:00")
    module.datetime.today += timedelta(days=3)
    try:
        await anna.tap("Book it")
        assert anna.text == "That time is not free any more.\n\nWhat time tomorrow?"
        await anna.tap("10:00", "Book it")
        assert [time for _, _, time, _ in bookings(module)] == ["2030-05-18T10:00"]
    finally:
        module.datetime.today -= timedelta(days=3)


async def test_the_receipt_stays_in_the_chat(barber: Any) -> None:
    anna, _ = barber
    await fill(anna, "Haircut", "10:00")
    await anna.tap("Book it", "My visits")
    receipt, visits = (message["text"] for message in anna.received[-2:])
    assert receipt == "Booked: Haircut, 15 May at 10:00, Anna."
    assert visits == "Your visits:\nHaircut, 15 May at 10:00"


async def test_other_people_and_groups_do_not_see_the_booking(barber: Any) -> None:
    anna, module = barber
    summary = await fill(anna, "Haircut", "10:00")
    await anna.tap("Book it", on=summary)
    boris, group = Person(anna.dispatcher, anna.bot, 2), {"id": -5, "type": "supergroup"}
    await boris.send("/start")
    (draft,) = module.db.execute("select draft from bookings").fetchone()
    for message in (boris.last, {**boris.last, "chat": group}):
        for data in (f"form|{draft}|confirm|3", "visits"):
            query = {"id": data, "from": boris.user, "chat_instance": "test", "data": data}
            await boris.feed(callback_query={**query, "message": message})
    seen = [message["text"] for chat in (2, -5) for message in boris.telegram.chats[chat].values()]
    assert not any("Haircut" in text for text in seen)


async def test_names_survive_a_parse_mode(barber: Any) -> None:
    anna, module = barber
    bot = Bot(FAKE_TOKEN, anna.telegram, default=DefaultBotProperties(parse_mode="HTML"))
    tom = Person(anna.dispatcher, bot)
    await fill(tom, "Haircut", "10:00", name="Tom <3 & Co")
    await tom.tap("Change name")
    assert tom.text.endswith("Now: Tom <3 & Co")
    await tom.tap("Back", "Book it")
    assert tom.text.endswith("Tom <3 & Co.")
    assert told(tom, module) == [tom.text]


async def test_two_people_want_the_same_time(barber: Any) -> None:
    anna, module = barber
    boris = Person(anna.dispatcher, anna.bot, 2)
    await fill(anna, "Haircut", "10:00")
    await fill(boris, "Haircut", "10:00", name="Boris")
    await anna.tap("Book it")
    await boris.tap("Book it")
    assert boris.text.startswith("That time is not free any more.")
    assert boris.labels()[:2] == ["12:00", "15:00"]
    await boris.tap("12:00", "Book it")
    assert [person for person, *_ in bookings(module)] == [1, 2]


async def test_an_outdated_summary_is_not_booked(barber: Any) -> None:
    anna, module = barber
    old = await fill(anna, "Haircut", "10:00")
    await anna.send("wait")  # the summary is repeated in a new message
    await anna.tap("Change time", "15:00")
    await anna.tap("Book it", on=old)
    assert bookings(module) == []
    chat = anna.telegram.chats[1]
    assert "15:00" in chat[old["message_id"]]["text"]


async def test_a_restart_closes_the_form_but_keeps_the_bookings(
    barber: Any, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    anna, module = barber
    summary = await fill(anna, "Haircut", "10:00")
    await anna.tap("Book it", on=summary)
    await anna.tap("My visits", "Book a visit", "Haircut")
    form = anna.last
    module.db.close()
    again = load("forms.md", tmp_path)
    monkeypatch.setattr(again, "datetime", Clock)
    anna = Person(again.make_dispatcher(), anna.bot)  # a new process: only the file is left
    await anna.tap("12:00", on=form)
    assert anna.text == f"{again.CLOSED}\n\nYour visits:\nHaircut, 15 May at 10:00"
    assert anna.labels() == ["Book a visit"]
    await anna.tap("Book it", on=summary)
    assert summary["message_id"] in anna.telegram.chats[1]
    assert "Booked: Haircut" in anna.telegram.chats[1][summary["message_id"]]["text"]
    again.db.close()


async def test_a_photo_card_opens_and_closes_in_one_message(tmp_path: Path) -> None:
    show_card, router = load("menus.md", tmp_path, block=1).show_card, Router()

    def keys(text: str, data: str) -> InlineKeyboardMarkup:
        button = InlineKeyboardButton(text=text, callback_data=data)
        return InlineKeyboardMarkup(inline_keyboard=[[button]])

    @router.callback_query(F.data == "card")
    async def card(query: CallbackQuery) -> None:
        await show_card(query, "Sencha", keys("Back", "list"), photo="file-id")

    @router.callback_query(F.data == "list")
    async def back(query: CallbackQuery) -> None:
        await show_card(query, "Teas", keys("Sencha", "card"))

    anna = Person(router)
    listed = keys("Sencha", "card").model_dump(exclude_none=True)
    first = anna.telegram.post(1, {"text": "Teas", "reply_markup": listed})
    await anna.tap("Sencha", "Sencha", on=first)  # twice, as people do
    assert [(m["message_id"], m["caption"]) for m in anna.received] == [
        (first["message_id"], "Sencha")
    ]
    photo = anna.last
    await asyncio.gather(*(anna.tap("Back", on=photo) for _ in range(2)))
    await anna.tap("Back", on=photo)
    assert [message["text"] for message in anna.received] == ["Teas"]

    await anna.tap("Sencha")
    photo = anna.last
    del anna.telegram.chats[1][photo["message_id"]]  # deleted by somebody else in the meantime
    await anna.tap("Back", on=photo)
    assert [message["text"] for message in anna.received] == ["Teas"]


def attached(name: str) -> dict[str, Any]:
    return {"file_id": "walk", "file_unique_id": "walk", "file_name": name, "file_size": 4}


async def test_a_file_comes_back_or_the_person_learns_why(tmp_path: Path) -> None:
    module = load("jobs.md", tmp_path)
    anna = Person(module.router)
    await anna.send(document=attached("prices.csv"))
    status, result = anna.received
    assert status["text"] == "“prices.csv” is ready."
    assert "reply_markup" not in status
    assert result["document"]["file_name"] == "prices.csv"

    async def broken(*args: Any, **kwargs: Any) -> Any:
        yield "café".encode("latin-1")

    anna.telegram.stream_content = broken
    await anna.send(document=attached("old.txt"))
    assert anna.text.startswith("I can't use “old.txt”.") and "Save it as UTF-8" in anna.text

    async def blank(*args: Any, **kwargs: Any) -> Any:
        yield b"\n \n"

    anna.telegram.stream_content = blank
    await anna.send(document=attached("blank.txt"))
    assert "nothing in it but empty lines" in anna.text
    await anna.send(document=attached("photo.jpg"))
    assert anna.text.startswith("I can't take “photo.jpg”.")
    assert not module.jobs


async def test_it_is_too_late_to_stop_what_is_being_sent(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    module = load("jobs.md", tmp_path)
    anna, sending, may_finish = Person(module.router), asyncio.Event(), asyncio.Event()
    send = Message.answer_document

    async def slowly(message: Message, *args: Any, **kwargs: Any) -> Any:
        sending.set()
        await may_finish.wait()
        return await send(message, *args, **kwargs)

    monkeypatch.setattr(Message, "answer_document", slowly)
    working = asyncio.create_task(anna.send(document=attached("prices.csv")))
    await sending.wait()
    await anna.tap("Stop")
    assert anna.telegram.log[-1][2] == "It is done already, the result is on its way."
    may_finish.set()
    await working
    assert [message.get("text") for message in anna.received] == ["“prices.csv” is ready.", None]


async def test_a_result_that_cannot_be_sent_does_not_leave_a_working_status(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    module = load("jobs.md", tmp_path)
    anna = Person(module.router)
    monkeypatch.setattr(module, "clean", lambda source: b"")  # Telegram refuses empty files
    await anna.send(document=attached("prices.csv"))
    assert [message["text"] for message in anna.received] == [
        "“prices.csv” could not be processed. Try again a little later."
    ]
    assert "reply_markup" not in anna.last


@pytest.mark.parametrize("stage", ["work", "upload"])
async def test_stopping_the_bot_stops_the_work(
    stage: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    module = load("jobs.md", tmp_path)
    anna, started, cancelled = Person(module.router), asyncio.Event(), asyncio.Event()

    async def endless(*args: Any) -> bytes:
        started.set()
        try:
            await asyncio.Event().wait()
        finally:
            cancelled.set()
        return b""

    owner, name = (module, "work") if stage == "work" else (Message, "answer_document")
    monkeypatch.setattr(owner, name, endless)
    sending = asyncio.create_task(anna.send(document=attached("prices.csv")))
    await started.wait()
    sending.cancel()
    await asyncio.wait_for(cancelled.wait(), 5)
    assert not module.jobs
    anna = Person(load("jobs.md", tmp_path).router, anna.bot)  # a new process

    async def too_late(query: CallbackQuery, text: str = "") -> bool:
        method = AnswerCallbackQuery(callback_query_id=query.id)
        raise TelegramBadRequest(method=method, message="Bad Request: query is too old")

    monkeypatch.setattr(CallbackQuery, "answer", too_late)  # the tap waited for the restart
    await anna.tap("Stop")
    assert anna.text == "This work is over. If you have no result, send the file again."
    assert "reply_markup" not in anna.last


async def test_a_stopped_job_sends_nothing_later(tmp_path: Path) -> None:
    module = load("jobs.md", tmp_path)
    anna, started, may_finish = Person(module.router), threading.Event(), threading.Event()

    def slow(source: bytes) -> bytes:
        started.set()
        may_finish.wait(5)
        return b"too late"

    module.clean = slow
    sending = asyncio.create_task(anna.send(document=attached("prices.csv")))
    try:
        assert await asyncio.to_thread(started.wait, 5)
        working = anna.last
        await anna.tap("Stop")
    finally:
        may_finish.set()
    await sending
    await anna.tap("Stop", on=working)
    assert [message["text"] for message in anna.received] == [
        "Stopped, nothing was done with “prices.csv”."
    ]
