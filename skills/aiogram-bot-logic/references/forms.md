# Forms with corrections and one safe confirm

A booking in four steps: service, time, name, summary. Back keeps the answers, a new service
drops only the time, /start and /help do not lose the draft, and a second “Book it” shows the
same booking. The owner hears about it once. The services, hours and the owner's chat are demo
data: ask for the real ones.

## What to keep when you adapt it

- **The draft ID is the operation.** It is in every button, so an old form cannot touch the
  new one, and it is the primary key, so the same form cannot be booked twice. Pass it as the
  idempotency key if the last step calls a payment or CRM service. `query.id` will not do: it
  is new for every tap.
- **Save, close the form, tell the owner, show.** In this order a lost reply costs nothing: the
  form is over, and every button it left behind opens the receipt. `save` looks at the time
  once more, because a summary can wait for days, and the database decides between two
  people. Only a new row is announced.
- **The receipt stays in the chat.** “My visits” opens below it, not in its place.
- **One thing at a time.** `SimpleEventIsolation` handles one person's messages and taps in
  turn. Without it a name and /cancel sent together run at once and mix the answers, even with
  memory storage.
- **The summary is what gets booked.** `edits` in the confirm button notices a summary that
  has become outdated in an older message.
- **Dependencies are a table.** Extend `DEPENDS_ON` instead of clearing the form. Say it if a
  change drops something the person had chosen.
- **Skip only what is optional.** Save an explicit “no comment”, otherwise `next_step` asks
  again.
- **Cancel is about the draft.** Cancelling a saved booking is another button on the booking,
  “Cancel my visit”, with a confirmation and the owner's terms.
- **Moving a saved booking is a new draft over it.** Fill the form with the saved answers, let
  the old booking stand until the confirm and replace it in the same transaction. If the new
  time is gone, the old one is still theirs. Offer “Keep it as it is”.

## The bot

```python
import secrets
import sqlite3
from contextlib import suppress
from datetime import datetime, timedelta
from typing import Any

from aiogram import Bot, Dispatcher, F, Router
from aiogram.exceptions import TelegramAPIError, TelegramBadRequest
from aiogram.filters import Command, CommandStart, StateFilter
from aiogram.filters.callback_data import CallbackData
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.fsm.storage.memory import SimpleEventIsolation
from aiogram.types import CallbackQuery, InlineKeyboardButton, InlineKeyboardMarkup, Message

Screen = tuple[str, InlineKeyboardMarkup]
SERVICES = {"cut": "Haircut", "beard": "Beard trim"}  # demo data
HOURS = {"cut": (10, 12, 15), "beard": (11,)}  # demo data
OWNER = 100  # demo data: the chat that hears about new bookings
STEPS = ("service", "time", "name")
DEPENDS_ON = {"service": ("time",)}
CLOSED = "The form is closed, nothing was booked."

db = sqlite3.connect("bookings.db")
db.execute(
    "create table if not exists bookings"
    " (draft text primary key, person integer, service text, time text unique, name text)"
)


class Booking(StatesGroup):
    service = State()
    time = State()
    name = State()
    check = State()


class Tap(CallbackData, prefix="form", sep="|"):  # "|" because a time contains ":"
    draft: str  # an old form's button must not change the new form
    do: str
    value: str = "-"  # not "": before aiogram 3.19 this filter would not match an empty part


def next_step(answers: dict[str, Any]) -> str:
    """The first question without an answer. With all of them, the summary."""
    return next((step for step in STEPS if not answers.get(step)), "check")


def free_times(service: str | None) -> list[str]:
    """Full dates, because a stored "tomorrow" is wrong a day later."""
    day = datetime.now().replace(minute=0) + timedelta(days=1)
    hours = HOURS.get(service or "", ())
    times = [day.replace(hour=hour).isoformat(timespec="minutes") for hour in hours]
    taken = {time for (time,) in db.execute("select time from bookings")}
    return [time for time in times if time not in taken]


def written(time: str) -> str:
    return f"{datetime.fromisoformat(time):%d %B at %H:%M}"


def draw_home(person: int, answers: dict[str, Any]) -> Screen:
    visits = db.execute(
        "select service, time from bookings where person = ? and time > ? order by time",
        (person, datetime.now().isoformat()),
    )
    lines = [f"{SERVICES[service]}, {written(time)}" for service, time in visits]
    text = "\n".join(["Your visits:", *lines]) if lines else "Barbershop. You have no visits yet."
    label = "Continue booking" if answers.get("draft") else "Book a visit"
    rows = [[InlineKeyboardButton(text=label, callback_data="book")]]
    return text, InlineKeyboardMarkup(inline_keyboard=rows)


def draw_step(step: str, answers: dict[str, Any]) -> Screen:
    def key(text: str, do: str, value: str = "-") -> InlineKeyboardButton:
        text = f"✓ {text}" if answers.get(do) == value else text
        data = Tap(draft=answers["draft"], do=do, value=value)
        return InlineKeyboardButton(text=text, callback_data=data.pack())

    rows: list[list[InlineKeyboardButton]] = []
    if step == "service":
        text = "What shall we do?"
        rows += [[key(title, "service", service)] for service, title in SERVICES.items()]
    elif step == "time":
        times = free_times(answers.get("service"))
        text = "What time tomorrow?" if times else "Tomorrow is full. Try another service."
        rows += [[key(time[-5:], "time", time) for time in times]] if times else []
    elif step == "name":
        text = "Your name? For example, Anna."
        text += f"\nNow: {answers['name']}" if answers.get("name") else ""
    else:
        service, time, name = (answers[field] for field in STEPS)
        text = f"{SERVICES[service]}\n{written(time)}\nName: {name}\n\nIs that right?"
        rows += [[key(f"Change {field}", "change", field)] for field in STEPS]
        rows += [[key("Book it", "confirm", str(answers.get("edits")))]]
    back = [] if step == "check" else [key("Back", "back", step)]
    return text, InlineKeyboardMarkup(inline_keyboard=[*rows, [*back, key("Cancel", "cancel")]])


async def show(
    target: Message | CallbackQuery, screen: Screen, note: str = "", new: bool = False
) -> None:
    """Answer the tap once and redraw its message, or send a new one if asked or if it is gone."""
    text, keys = screen
    text = f"{note}\n\n{text}" if note else text
    message = target if isinstance(target, Message) else target.message
    if isinstance(target, CallbackQuery):
        with suppress(TelegramBadRequest):  # the tap is too old to answer, but not to act on
            await target.answer()
        if isinstance(message, Message) and not new:
            try:
                await message.edit_text(text, reply_markup=keys, parse_mode=None)
                return
            except TelegramBadRequest as error:
                if "not modified" in error.message:  # the second of two taps
                    return
    if message:  # no parse mode: a name or a title may contain "<"
        await message.answer(text, reply_markup=keys, parse_mode=None)


async def go_home(
    target: Message | CallbackQuery, state: FSMContext, note: str = "", new: bool = False
) -> None:
    """The draft stays and can be continued, but no question is open any more."""
    await state.set_state(None)
    await show(target, draw_home(state.key.user_id, await state.get_data()), note, new)


async def ask(
    target: Message | CallbackQuery, state: FSMContext, step: str = "", note: str = ""
) -> None:
    """Show this step, or else the first one without an answer."""
    answers = await state.get_data()
    step = step or next_step(answers)
    await state.set_state(getattr(Booking, step))
    await show(target, draw_step(step, answers), note)


async def keep(state: FSMContext, field: str, value: str) -> None:
    """Remember an answer and drop only those that depended on the old one."""
    answers = await state.get_data()
    if answers.get(field) != value:
        for dependent in DEPENDS_ON.get(field, ()):
            answers.pop(dependent, None)
        answers |= {field: value, "edits": answers.get("edits", 0) + 1}
        await state.set_data(answers)


async def is_open(query: CallbackQuery, callback_data: Tap, state: FSMContext) -> bool:
    """Whether the button belongs to the form being filled in, not to an earlier one."""
    return (await state.get_data()).get("draft") == callback_data.draft


async def start(message: Message, state: FSMContext) -> None:
    await go_home(message, state)


async def cancel_by_command(message: Message, state: FSMContext) -> None:
    note = CLOSED if (await state.get_data()).get("draft") else "There is nothing to cancel."
    await state.clear()
    await go_home(message, state, note)


async def help_command(message: Message, state: FSMContext) -> None:
    text = "/start shows your visits\n/cancel drops an unfinished booking"
    if current := await state.get_state():
        await ask(message, state, current.split(":")[1], text)
    else:
        await message.answer(text)


async def begin(query: CallbackQuery, state: FSMContext) -> None:
    if not (await state.get_data()).get("draft"):
        await state.update_data(draft=secrets.token_hex(8))
    await ask(query, state)


async def visits(query: CallbackQuery, state: FSMContext) -> None:
    await go_home(query, state, new=True)  # the receipt stays in the chat


async def cancel(query: CallbackQuery, state: FSMContext) -> None:
    await state.clear()
    await go_home(query, state, CLOSED)


async def back(query: CallbackQuery, callback_data: Tap, state: FSMContext) -> None:
    answers, position = await state.get_data(), STEPS.index(callback_data.value)
    if next_step(answers) == "check":  # the correction began on the summary
        await ask(query, state)
    elif position:
        await ask(query, state, STEPS[position - 1])
    else:
        await go_home(query, state)


async def change(query: CallbackQuery, callback_data: Tap, state: FSMContext) -> None:
    await ask(query, state, callback_data.value)


async def choose(query: CallbackQuery, callback_data: Tap, state: FSMContext) -> None:
    field, value = callback_data.do, callback_data.value
    if field == "time" and value not in free_times((await state.get_data()).get("service")):
        await ask(query, state, "time", "That time is not free any more.")
        return
    await keep(state, field, value)
    await ask(query, state)


async def got_name(message: Message, state: FSMContext) -> None:
    name = " ".join((message.text or "").split())
    if not 2 <= len(name) <= 60:
        await ask(message, state, "name", "The name has to be 2 to 60 characters long.")
        return
    await keep(state, "name", name)
    await ask(message, state)


async def not_an_answer(message: Message, state: FSMContext) -> None:
    step = str(await state.get_state()).split(":")[1]
    note = "I need your name as text." if step == "name" else "Please choose with a button."
    await ask(message, state, step, note)


def save(draft: str, person: int, answers: dict[str, Any]) -> bool:
    """Make a new booking if the time is free. The database decides between two people."""
    if answers["time"] not in free_times(answers["service"]):  # the summary may be days old
        return False
    row = (draft, person, *(answers[field] for field in STEPS))
    with db:
        done = db.execute("insert or ignore into bookings values (?, ?, ?, ?, ?)", row)
    return done.rowcount == 1


def draw_receipt(draft: str, person: int) -> Screen | None:
    found = db.execute(
        "select service, time, name from bookings where draft = ? and person = ?", (draft, person)
    )
    if (booking := found.fetchone()) is None:
        return None
    service, time, name = booking
    rows = [[InlineKeyboardButton(text="My visits", callback_data="visits")]]
    text = f"Booked: {SERVICES[service]}, {written(time)}, {name}."
    return text, InlineKeyboardMarkup(inline_keyboard=rows)


async def confirm(query: CallbackQuery, callback_data: Tap, state: FSMContext, bot: Bot) -> None:
    answers = await state.get_data()
    if next_step(answers) != "check" or callback_data.value != str(answers.get("edits")):
        await ask(query, state, note="The answers have changed since then.")
        return
    is_new = save(callback_data.draft, query.from_user.id, answers)
    receipt = draw_receipt(callback_data.draft, query.from_user.id)
    if receipt is None:
        await state.update_data(time=None)
        await ask(query, state, note="That time is not free any more.")
        return
    await state.clear()  # from now on every button of this form opens the receipt
    if is_new:
        with suppress(TelegramAPIError):  # the booking is safe even if this message is not
            await bot.send_message(OWNER, receipt[0], parse_mode=None)
    await show(query, receipt)


async def anything_else(message: Message, state: FSMContext) -> None:
    await go_home(message, state)


async def closed_form(query: CallbackQuery, state: FSMContext) -> None:
    """The form was booked, cancelled or replaced, but its message is still in the chat."""
    draft = f"{query.data}|".split("|")[1]
    if receipt := draw_receipt(draft, query.from_user.id):
        await show(query, receipt)
    else:
        await go_home(query, state, CLOSED)


def make_dispatcher() -> Dispatcher:
    """Everything the bot reacts to, in the order in which it is tried.

    A router belongs to one dispatcher, so every call makes a new one. Tests need that.
    """
    router = Router()
    router.message.filter(F.chat.type == "private")  # here the chat ID is the person's ID
    router.callback_query.filter(F.message.chat.type == "private")

    on_message = router.message.register
    on_message(start, CommandStart())  # commands first, so no question takes them for an answer
    on_message(cancel_by_command, Command("cancel"))
    on_message(help_command, Command("help"))
    on_message(got_name, Booking.name, F.text, ~F.text.startswith("/"))
    on_message(not_an_answer, StateFilter(Booking))

    on_tap = router.callback_query.register
    on_tap(begin, F.data == "book")
    on_tap(visits, F.data == "visits")
    on_tap(cancel, Tap.filter(F.do == "cancel"), is_open)
    on_tap(back, Tap.filter(F.do == "back"), is_open)
    on_tap(change, Tap.filter(F.do == "change"), is_open)
    on_tap(choose, Tap.filter(F.do.in_({"service", "time"})), is_open)
    on_tap(confirm, Tap.filter(F.do == "confirm"), is_open)

    on_message(anything_else)  # these two have no filter: keep them last in the whole bot
    on_tap(closed_form)

    # One person's messages and taps wait for each other, so two of them cannot mix.
    dispatcher = Dispatcher(events_isolation=SimpleEventIsolation())
    dispatcher.include_router(router)
    return dispatcher
```

## What this version can and cannot do

It is one process with one file. Bookings survive a restart. Unfinished forms do not, because
`Dispatcher()` keeps them in memory: the old buttons then say the form is closed. If losing a
half-filled form hurts, use persistent
[FSM storage](https://docs.aiogram.dev/en/v3.34.0/dispatcher/finite_state_machine/storages.html)
and check prices again when an old draft is continued. Several processes also need
`RedisEventIsolation` ([FSM](../../aiogram-fsm/SKILL.md), if installed) and one database with
the same unique constraints.

`sqlite3` blocks the loop for a moment, which is fine for a small bot. The hours are in the
server's time zone; use the shop's. A message to the owner can get lost, so give them a list of
bookings too if they rely on it.
