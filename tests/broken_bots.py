"""Small bots with one mistake each. The key in ``MISTAKES`` is what the walk must report."""

import asyncio
import sqlite3
from pathlib import Path

from aiogram import Bot, Dispatcher, F
from aiogram.client.default import DefaultBotProperties
from aiogram.filters import Command, CommandStart, StateFilter
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import (
    CallbackQuery,
    FSInputFile,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    Message,
)
from aiogram.utils.callback_answer import CallbackAnswerMiddleware


class Form(StatesGroup):
    name = State()
    phone = State()
    check = State()


def keys(*rows: tuple[str, str]) -> InlineKeyboardMarkup:
    buttons = [[InlineKeyboardButton(text=text, callback_data=data)] for text, data in rows]
    return InlineKeyboardMarkup(inline_keyboard=buttons)


def menu(*rows: tuple[str, str]) -> Dispatcher:
    dp = Dispatcher()

    @dp.message(CommandStart())
    async def start(message: Message) -> None:
        await message.answer("Menu", reply_markup=keys(*rows))

    return dp


def orders() -> sqlite3.Connection:
    db = sqlite3.connect(":memory:")
    db.execute("create table orders (id integer primary key, person integer)")
    return db


def back_to_first_page() -> Dispatcher:
    dp = menu(("Tea", "page:0"))

    @dp.callback_query(F.data.startswith("page:"))
    async def page(query: CallbackQuery) -> None:
        number = int(query.data.split(":")[1])
        items = [(f"Tea {i}", f"tea:{i}") for i in range(number * 2, number * 2 + 2)]
        more = [("Next", "page:1")] if number == 0 else [("Back", "page:0")]
        await query.answer()
        await query.message.edit_text(f"Teas, page {number + 1}", reply_markup=keys(*items, *more))

    @dp.callback_query(F.data.startswith("tea:"))
    async def tea(query: CallbackQuery) -> None:
        await query.answer()
        text = f"Tea number {query.data.split(':')[1]}"
        await query.message.edit_text(text, reply_markup=keys(("Back", "page:0")))

    return dp


def item_by_position() -> Dispatcher:
    dp, saved = menu(("My teas", "list")), ["Assam", "Sencha", "Oolong"]

    @dp.callback_query(F.data == "list")
    async def show(query: CallbackQuery) -> None:
        await query.answer()
        items = [(name, f"open:{index}") for index, name in enumerate(saved)]
        await query.message.edit_text("My teas", reply_markup=keys(*items))

    @dp.callback_query(F.data.startswith("open:"))
    async def card(query: CallbackQuery) -> None:
        index = min(int(query.data.split(":")[1]), len(saved) - 1)
        await query.answer()
        buttons = keys(("Remove", f"remove:{index}"), ("Back", "list"))
        await query.message.edit_text(f"Tea: {saved[index]}", reply_markup=buttons)

    @dp.callback_query(F.data.startswith("remove:"))
    async def remove(query: CallbackQuery) -> None:
        saved.pop(int(query.data.split(":")[1]))
        await query.answer("Removed")
        await query.message.edit_text("Removed", reply_markup=keys(("Back", "list")))

    return dp


def back_skips_the_list() -> Dispatcher:
    dp, back = menu(("Teas", "teas"), ("Prices", "prices")), ("Back", "menu")

    @dp.callback_query(F.data == "teas")
    async def teas(query: CallbackQuery) -> None:
        await query.answer()
        await query.message.edit_text("Teas", reply_markup=keys(("Assam", "assam"), back))

    @dp.callback_query(F.data.in_({"assam", "prices"}))
    async def show(query: CallbackQuery) -> None:
        await query.answer()
        await query.message.edit_text(f"About {query.data}", reply_markup=keys(back))

    @dp.callback_query(F.data == "menu")
    async def home(query: CallbackQuery) -> None:
        await query.answer()
        rows = ("Teas", "teas"), ("Prices", "prices")
        await query.message.edit_text("Menu", reply_markup=keys(*rows))

    return dp


def form(dp: Dispatcher, *, cancel: bool = True, anything: bool = True) -> Dispatcher:
    """Name, phone, done. The variants below break one thing each."""

    @dp.callback_query(F.data == "form")
    async def begin(query: CallbackQuery, state: FSMContext) -> None:
        await state.set_state(Form.name)
        await query.answer()
        await query.message.answer("Your name?")

    if cancel:

        @dp.message(Command("cancel"), StateFilter("*"))
        async def stop(message: Message, state: FSMContext) -> None:
            await state.clear()
            await message.answer("Cancelled")

    text = F.text & ~F.text.startswith("/")

    @dp.message(Form.name, text)
    async def name(message: Message, state: FSMContext) -> None:
        await state.update_data(name=message.text)
        await state.set_state(Form.phone)
        await message.answer("Your phone?")

    @dp.message(Form.phone, text)
    async def phone(message: Message, state: FSMContext) -> None:
        await state.clear()
        await message.answer("Thank you!")

    if anything:

        @dp.message(StateFilter(Form))
        async def other(message: Message) -> None:
            await message.answer("Please answer with text")

    return dp


def command_taken_as_answer() -> Dispatcher:
    dp = menu(("Apply", "form"))

    @dp.callback_query(F.data == "form")
    async def begin(query: CallbackQuery, state: FSMContext) -> None:
        await state.set_state(Form.name)
        await query.answer()
        await query.message.answer("Your name? /cancel to stop")

    @dp.message(Form.name)
    async def name(message: Message, state: FSMContext) -> None:
        await state.update_data(name=message.text)
        await message.answer(f"Hello, {message.text}")

    return dp


def command_repeated_as_answer() -> Dispatcher:
    dp = menu(("Apply", "form"))

    @dp.callback_query(F.data == "form")
    async def begin(query: CallbackQuery, state: FSMContext) -> None:
        await state.set_state(Form.name)
        await query.answer()
        await query.message.answer("Your name? /cancel to stop")

    @dp.message(Form.name)
    async def name(message: Message, state: FSMContext) -> None:
        await state.clear()
        await message.answer(f"Thank you, {message.text}")

    return dp


def form_without_exit() -> Dispatcher:
    dp = Dispatcher()

    @dp.message(CommandStart(), StateFilter(None))
    async def start(message: Message) -> None:
        await message.answer("Menu", reply_markup=keys(("Apply", "form")))

    return form(dp, cancel=False)


def form_ignores_stickers() -> Dispatcher:
    return form(menu(("Apply", "form")), anything=False)


def form_without_correction() -> Dispatcher:
    return form(menu(("Apply", "form")))


def help_drops_form() -> Dispatcher:
    dp = menu(("Apply", "form"))

    @dp.message(Command("help"))
    async def help_(message: Message, state: FSMContext) -> None:
        await state.clear()
        await message.answer("Press Apply to begin")

    return form(dp)


def back_forgets_answers() -> Dispatcher:
    dp = menu(("Apply", "form"))

    @dp.message(Form.phone, F.text)
    async def phone(message: Message, state: FSMContext) -> None:
        await state.update_data(phone=message.text)
        await state.set_state(Form.check)
        await message.answer("Is that right?", reply_markup=keys(("Back", "back")))

    @dp.callback_query(F.data == "back")
    async def back(query: CallbackQuery, state: FSMContext) -> None:
        await state.set_data({})
        await state.set_state(Form.phone)
        await query.answer()
        await query.message.edit_text("Your phone?")

    return form(dp)


def cancel_does_nothing() -> Dispatcher:
    dp = menu(("Apply", "form"))

    @dp.callback_query(F.data == "form")
    async def begin(query: CallbackQuery, state: FSMContext) -> None:
        await state.set_state(Form.check)
        await query.answer()
        await query.message.answer("Send it?", reply_markup=keys(("Cancel", "cancel")))

    @dp.callback_query(F.data == "cancel")
    async def cancel(query: CallbackQuery) -> None:
        await query.answer()
        await query.message.edit_text("Cancelled")

    return dp


def two_presses_race() -> Dispatcher:
    dp, db = menu(("Order", "order")), orders()

    @dp.callback_query(F.data == "order")
    async def order(query: CallbackQuery) -> None:
        await query.answer()
        person = (query.from_user.id,)
        known = db.execute("select 1 from orders where person = ?", person).fetchone()
        await asyncio.sleep(0.2)  # the kitchen is asked first
        if known is None:
            db.execute("insert into orders (person) values (?)", person)
            db.commit()
            await query.message.edit_text("Ordered")

    return dp


def saved_after_a_telegram_call() -> Dispatcher:
    dp, db = menu(("Order", "order")), orders()

    @dp.callback_query(F.data == "order")
    async def order(query: CallbackQuery) -> None:
        person = (query.from_user.id,)
        if db.execute("select 1 from orders where person = ?", person).fetchone():
            await query.answer("Ordered already")
            return
        await query.answer()  # another press is handled in the meantime
        db.execute("insert into orders (person) values (?)", person)
        db.commit()
        await query.message.edit_text("Ordered")

    return dp


def two_presses_take_two() -> Dispatcher:
    dp, db = menu(("Buy", "buy")), orders()
    db.execute("create table stock (pieces integer)")
    db.execute("insert into stock values (5)")
    db.commit()

    @dp.callback_query(F.data == "buy")
    async def buy(query: CallbackQuery) -> None:
        person = (query.from_user.id,)
        known = db.execute("select 1 from orders where person = ?", person).fetchone()
        await query.answer("It is yours")
        if known is None:
            db.execute("insert or replace into orders values (1, ?)", person)
            db.execute("update stock set pieces = pieces - 1")
            db.commit()

    return dp


def ask_the_owner(db: sqlite3.Connection) -> Dispatcher:
    dp = menu(("Order", "order"))

    @dp.callback_query(F.data == "order")
    async def order(query: CallbackQuery) -> None:
        client = query.from_user.id
        await query.answer("Wait for our call")
        if db.execute("select 1 from orders where person = ?", (client,)).fetchone() is None:
            db.execute("insert into orders (person) values (?)", (client,))
            db.commit()
            accept = keys(("Accept", f"accept:{client}"))
            await query.bot.send_message(100, "A new order", reply_markup=accept)
            await query.bot.send_message(100, "Pack it today")

    return dp


def owner_tells_the_client_twice() -> Dispatcher:
    dp = ask_the_owner(orders())

    @dp.callback_query(F.data.startswith("accept:"))
    async def accept(query: CallbackQuery) -> None:
        await query.answer("Accepted")
        await query.bot.send_message(int(query.data.split(":")[1]), "We are packing your order")
        await query.message.edit_reply_markup()

    return dp


def owner_takes_two() -> Dispatcher:
    db = orders()
    db.execute("create table stock (pieces integer)")
    db.execute("insert into stock values (5)")
    db.commit()
    dp, accepted = ask_the_owner(db), set()

    @dp.callback_query(F.data.startswith("accept:"))
    async def accept(query: CallbackQuery) -> None:
        known = query.data in accepted
        await query.answer("Accepted")
        if not known:
            accepted.add(query.data)
            db.execute("update stock set pieces = pieces - 1")
            db.commit()

    return dp


def work_fails_in_the_background() -> Dispatcher:
    dp, running = menu(("Report", "report")), set()

    async def work() -> None:
        await asyncio.sleep(1)
        raise ValueError("no prices for today")

    @dp.callback_query(F.data == "report")
    async def report(query: CallbackQuery) -> None:
        await query.answer("The report is on its way")
        running.add(asyncio.create_task(work()))

    return dp


def order_never_committed() -> Dispatcher:
    dp, db = menu(("Order", "order")), orders()

    @dp.callback_query(F.data == "order")
    async def order(query: CallbackQuery) -> None:
        db.execute("insert into orders (person) values (?)", (query.from_user.id,))
        Path("last-order.txt").write_text("a file needs no commit")
        await query.answer()
        await query.message.edit_text("Ordered")

    return dp


def order_never_committed_by_an_own_class() -> Dispatcher:
    class Database(sqlite3.Connection):
        pass

    dp, db = menu(("Order", "order")), sqlite3.connect("orders.db", factory=Database)
    db.execute("create table if not exists orders (person integer unique)")

    @dp.callback_query(F.data == "order")
    async def order(query: CallbackQuery) -> None:
        db.execute("insert or ignore into orders values (?)", (query.from_user.id,))
        await query.answer("Ordered")

    return dp


def order_kept_in_a_list() -> Dispatcher:
    dp, taken = menu(("Order", "order")), []

    @dp.callback_query(F.data == "order")
    async def order(query: CallbackQuery) -> None:
        taken.append(query.from_user.id)
        await query.answer("Ordered")
        await query.message.edit_reply_markup()

    return dp


def nothing_after_a_lost_reply() -> Dispatcher:
    dp, db = menu(("Order", "order")), orders()

    @dp.callback_query(F.data == "order")
    async def order(query: CallbackQuery) -> None:
        person = (query.from_user.id,)
        await query.answer()
        if db.execute("select 1 from orders where person = ?", person).fetchone():
            await query.message.edit_text("This session has expired")
            return
        db.execute("insert into orders (person) values (?)", person)
        db.commit()
        await query.message.edit_text("Your table is booked for tonight")

    return dp


def reply_gets_lost() -> Dispatcher:
    dp, db = menu(("Order", "order")), orders()
    finished: set[int] = set()

    @dp.callback_query(F.data == "order")
    async def order(query: CallbackQuery) -> None:
        await query.answer()
        if query.message.message_id not in finished:
            db.execute("insert into orders (person) values (?)", (query.from_user.id,))
            db.commit()
            await query.message.edit_text("Ordered")
            finished.add(query.message.message_id)

    return dp


def answered_twice() -> Dispatcher:
    dp = menu(("Like", "like"))
    dp.callback_query.middleware(CallbackAnswerMiddleware())

    @dp.callback_query(F.data == "like")
    async def like(query: CallbackQuery) -> None:
        await query.answer()
        await query.message.answer("Thanks!")

    return dp


def slow_answer() -> Dispatcher:
    dp = menu(("Report", "report"))

    @dp.callback_query(F.data == "report")
    async def report(query: CallbackQuery) -> None:
        await asyncio.sleep(8)
        await query.message.answer("The report is ready")
        await query.answer()

    return dp


def choice_kept_in_memory() -> Dispatcher:
    dp = Dispatcher()

    @dp.message(CommandStart())
    async def start(message: Message, state: FSMContext) -> None:
        await state.clear()
        await message.answer(
            "Menu", reply_markup=keys(("Tea", "open:Tea"), ("Coffee", "open:Coffee"))
        )

    @dp.callback_query(F.data.startswith("open:"))
    async def section(query: CallbackQuery, state: FSMContext) -> None:
        name = query.data.split(":")[1]
        await state.update_data(section=name)
        await query.answer()
        await query.message.answer(name, reply_markup=keys(("Prices", "prices")))

    @dp.callback_query(F.data == "prices")
    async def prices(query: CallbackQuery, state: FSMContext) -> None:
        name = (await state.get_data()).get("section", "Unknown")
        await query.answer()
        await query.message.answer(f"{name} prices")

    return dp


def lost_after_restart() -> Dispatcher:
    dp = menu(("Apply", "form"))

    @dp.callback_query(F.data == "form")
    async def begin(query: CallbackQuery, state: FSMContext) -> None:
        await state.set_state(Form.check)
        await query.answer()
        await query.message.answer("Send it?", reply_markup=keys(("Send", "send")))

    @dp.callback_query(Form.check, F.data == "send")
    async def send(query: CallbackQuery, state: FSMContext) -> None:
        await state.clear()
        await query.answer()
        await query.message.edit_text("Sent")

    @dp.message(StateFilter(Form))
    async def other(message: Message) -> None:
        await message.answer("Press Send or /start")

    return dp


def button_data_too_long() -> Dispatcher:
    return menu(("Tea", "tea:" + "x" * 70))


def greeting(parse_mode: str, text: str) -> tuple[Bot, Dispatcher]:
    dp = Dispatcher()

    @dp.message(CommandStart())
    async def start(message: Message) -> None:
        await message.answer(text.format(message.from_user.first_name))

    return Bot("123456:TEST", default=DefaultBotProperties(parse_mode=parse_mode)), dp


def unescaped_name_in_html() -> tuple[Bot, Dispatcher]:
    return greeting("HTML", "Hello, <b>{}</b>")


def unescaped_name_in_markdown() -> tuple[Bot, Dispatcher]:
    return greeting("Markdown", "*Hello*, {}")


def unescaped_point_in_markdown_v2() -> tuple[Bot, Dispatcher]:
    return greeting("MarkdownV2", "*Hello*\\! We are open.")


def missing_file() -> Dispatcher:
    dp = menu(("Prices", "prices"))

    @dp.callback_query(F.data == "prices")
    async def prices(query: CallbackQuery) -> None:
        await query.answer()
        await query.message.answer_document(FSInputFile("prices.pdf"))

    return dp


def photo_edited_as_text() -> Dispatcher:
    dp = menu(("Tea", "photo"), ("About", "about"))

    @dp.callback_query(F.data == "photo")
    async def photo(query: CallbackQuery) -> None:
        await query.answer()
        await query.message.answer_photo("file-id", "Sencha", reply_markup=keys(("Back", "menu")))

    @dp.callback_query(F.data.in_({"menu", "about"}))
    async def back(query: CallbackQuery) -> None:
        await query.answer()
        await query.message.edit_text(f"Text: {query.data}", reply_markup=keys(("Tea", "photo")))

    return dp


def dead_end() -> Dispatcher:
    dp = menu(("Prices", "prices"), ("About", "about"))

    @dp.callback_query(F.data.in_({"prices", "about"}))
    async def show(query: CallbackQuery) -> None:
        await query.answer()
        await query.message.edit_text(f"Here are the {query.data}")

    return dp


def button_from_last_year() -> Dispatcher:
    dp = menu(("Prices", "prices"))

    @dp.callback_query(F.data == "prices")
    async def prices(query: CallbackQuery) -> None:
        await query.answer()
        await query.message.answer("Tea: 5")

    return dp


def silent_button() -> Dispatcher:
    dp = menu(("Prices", "prices"))

    @dp.callback_query()
    async def nothing(query: CallbackQuery) -> None:
        await query.answer()

    return dp


def anyone_can_press() -> Dispatcher:
    dp, volume = Dispatcher(), {}

    @dp.message(Command("settings"))
    async def settings(message: Message) -> None:
        owner = message.from_user.id
        await message.answer("Volume 0", reply_markup=keys(("Louder", f"louder:{owner}")))

    @dp.callback_query(F.data.startswith("louder:"))
    async def louder(query: CallbackQuery) -> None:
        owner = int(query.data.split(":")[1])
        volume[owner] = volume.get(owner, 0) + 1
        await query.answer()
        await query.message.edit_text(
            f"Volume {volume[owner]}", reply_markup=keys(("Louder", f"louder:{owner}"))
        )

    return dp


def no_start() -> Dispatcher:
    dp = Dispatcher()

    @dp.message(Command("ping"))
    async def ping(message: Message) -> None:
        await message.answer("pong")

    return dp


MISTAKES = {
    "back_to_first_page": "wrong-way-back",
    "back_skips_the_list": "wrong-way-back",
    "item_by_position": "wrong-item",
    "command_taken_as_answer": "eaten-command",
    "command_repeated_as_answer": "eaten-command",
    "form_without_exit": "trapped",
    "form_ignores_stickers": "silence",
    "form_without_correction": "no-correction",
    "help_drops_form": "help-loses-form",
    "back_forgets_answers": "back-loses-answers",
    "cancel_does_nothing": "cancel-fails",
    "order_kept_in_a_list": "done-twice",
    "two_presses_race": "done-twice",
    "saved_after_a_telegram_call": "done-twice",
    "two_presses_take_two": "done-twice",
    "owner_tells_the_client_twice": "done-twice",
    "owner_takes_two": "done-twice",
    "work_fails_in_the_background": "crash",
    "order_never_committed": "not-saved",
    "order_never_committed_by_an_own_class": "not-saved",
    "nothing_after_a_lost_reply": "lost-reply",
    "reply_gets_lost": "done-twice",
    "answered_twice": "answered-twice",
    "slow_answer": "spinner",
    "choice_kept_in_memory": "old-menu",
    "lost_after_restart": "spinner",
    "button_data_too_long": "crash",
    "unescaped_name_in_html": "crash",
    "unescaped_name_in_markdown": "crash",
    "unescaped_point_in_markdown_v2": "crash",
    "missing_file": "crash",
    "photo_edited_as_text": "crash",
    "dead_end": "one-way",
    "button_from_last_year": "retired-button",
    "silent_button": "silence",
    "anyone_can_press": "stranger",
    "no_start": "no-start",
}
