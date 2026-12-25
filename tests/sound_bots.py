"""Bots without a mistake. The walk must have nothing to say about them."""

import asyncio
import secrets
import sqlite3
import tempfile
import time
from contextlib import closing, suppress
from pathlib import Path

from aiogram import Dispatcher, F
from aiogram.exceptions import TelegramAPIError, TelegramBadRequest
from aiogram.filters import CommandStart
from aiogram.types import CallbackQuery, InlineKeyboardButton, InlineKeyboardMarkup, Message

CACHE = "file:prices?mode=memory&cache=shared"
Rows = list[tuple[str, str]]


def keys(rows: Rows) -> InlineKeyboardMarkup:
    buttons = [[InlineKeyboardButton(text=text, callback_data=data)] for text, data in rows]
    return InlineKeyboardMarkup(inline_keyboard=buttons)


def kitchen() -> Dispatcher:
    """Folders, startup and shutdown, databases, locks, a log, markup, codes and slow work."""
    dp, turn, busy = Dispatcher(), asyncio.Lock(), set()
    folder, mark = Path("data"), Path(tempfile.gettempdir()) / "tea-bot"
    title = "Tea again" if folder.exists() or mark.exists() else "Tea"
    folder.mkdir(exist_ok=True)
    mark.touch()
    guard = sqlite3.connect("guard.db", timeout=0)  # it lets one process run at a time
    guard.execute("begin immediate")
    cache = sqlite3.connect(CACHE, uri=True)
    cache.execute("create table prices (tea text)")
    cache.execute("insert into prices values ('Sencha')")
    cache.commit()
    db = sqlite3.connect("shop.db")
    db.execute("create table if not exists orders (person integer, number text)")
    db.execute("create table if not exists likes (person integer unique)")

    @dp.startup()
    async def lock() -> None:
        (folder / "lock").touch(exist_ok=False)

    @dp.shutdown()
    async def unlock() -> None:
        (folder / "lock").unlink()

    @dp.message(CommandStart())
    async def start(message: Message) -> None:
        rows = [("Report", "report"), ("Order", "order"), ("Like", "like")]
        await message.answer(title, parse_mode="HTML", reply_markup=keys(rows))

    @dp.callback_query(F.data == "report")
    async def report(query: CallbackQuery) -> None:
        busy.add(asyncio.create_task(asyncio.sleep(60)))  # nobody waits for this
        await asyncio.sleep(0)
        await query.answer()
        if isinstance(query.message, Message):
            try:
                await query.message.edit_text(f"<b>{title}</b>", parse_mode="HTML")
            except TelegramBadRequest:  # pressed twice
                return
        await asyncio.to_thread(time.sleep, 30)
        (tea,) = sqlite3.connect(CACHE, uri=True).execute("select tea from prices").fetchone()
        await query.message.answer(f"*{tea}*\\: `5.00`", parse_mode="MarkdownV2")

    @dp.callback_query(F.data == "order")
    async def order(query: CallbackQuery) -> None:
        person = (query.from_user.id,)
        with Path("clicks.jsonl").open("a") as clicks:
            clicks.write('"order"\n')
        async with turn:  # a second press waits here
            found = db.execute("select number from orders where person = ?", person).fetchone()
            if found:
                await query.answer(f"Ordered already, number {found[0]}")
                return
            number = secrets.token_hex(3)
            await query.answer()
            with closing(sqlite3.connect("shop.db", isolation_level=None)) as own:
                own.execute("insert into orders values (?, ?)", (*person, number))  # saved at once
                own.execute("begin")
                own.execute("select count(*) from orders").fetchone()
            with suppress(TelegramAPIError):
                await query.bot.send_message(100, f"A new order from {query.from_user.id}")
            await query.message.answer(f"Ordered, number {number}")

    @dp.callback_query(F.data == "like")
    async def like(query: CallbackQuery) -> None:
        await query.answer("You like it")
        try:
            db.execute("insert into likes values (?)", (query.from_user.id,))
            db.commit()
        except sqlite3.IntegrityError:  # liked before; this leaves a transaction open
            return

    @dp.callback_query()
    async def anything(query: CallbackQuery) -> None:
        await query.answer("The report is on its way")

    return dp


def counter() -> Dispatcher:
    """Every press is meant to count, and the button shows the number."""
    dp, db = Dispatcher(), sqlite3.connect("steps.db")
    db.execute("create table if not exists steps (person integer)")

    @dp.message(CommandStart())
    async def start(message: Message) -> None:
        await message.answer("Steps", reply_markup=keys([("Add one (0)", "add")]))

    @dp.callback_query(F.data == "add")
    async def add(query: CallbackQuery) -> None:
        db.execute("insert into steps values (?)", (query.from_user.id,))
        db.commit()
        (count,) = db.execute("select count(*) from steps").fetchone()
        await query.answer()
        await query.bot.edit_message_text(
            "Steps",
            chat_id=query.message.chat.id,
            message_id=query.message.message_id,
            reply_markup=keys([(f"Add one ({count})", "add")]),
        )

    @dp.callback_query()
    async def other(query: CallbackQuery) -> None:
        await query.answer("Send /start to begin again")

    return dp


def shelf() -> Dispatcher:
    """Cards titled like their list, [Keep it], a switch, a shortcut and a log of presses."""
    dp, seen = Dispatcher(), set()
    db = sqlite3.connect("teas.db")
    db.execute("create table if not exists presses (person integer, data text)")
    db.execute("create table if not exists quiet (person integer unique)")
    db.execute("create table if not exists teas (name text unique)")
    db.executemany("insert or ignore into teas values (?)", [("Assam",), ("Sencha",)])
    db.commit()

    @dp.callback_query.outer_middleware()
    async def once(handler, query, data):
        db.execute("insert into presses values (?, ?)", (query.from_user.id, query.data))
        db.commit()
        if query.id not in seen:
            seen.add(query.id)
            await handler(query, data)

    def screen(action: str, name: str, person: int) -> tuple[str, Rows]:
        names = [name for (name,) in db.execute("select name from teas")]
        if action == "tea" and name in names:
            rows = [("Remove", f"ask:{name}"), ("Prices", "prices"), ("Back", "teas")]
            return f"My teas\n\n{name}", rows
        if action == "ask" and name in names:
            rows = [("Yes, remove", f"remove:{name}"), ("Keep it", f"tea:{name}")]
            return f"Remove {name}?", rows
        if action in ("teas", "tea", "ask"):
            note = "" if action == "teas" else f"\n\n{name} is not here any more"
            return f"My teas{note}", [*((n, f"tea:{n}") for n in names), ("Back", "menu")]
        if action == "prices":
            return "Every tea is 5 euros", [("Back", "menu")]
        if action == "bell":
            quiet = db.execute("select 1 from quiet where person = ?", (person,)).fetchone()
            now, other = ("off", "on") if quiet else ("on", "off")
            return f"Reminders are {now}", [(f"Turn {other}", f"turn:{other}"), ("Back", "menu")]
        return "Menu", [("My teas", "teas"), ("Prices", "prices"), ("Reminders", "bell")]

    @dp.message(CommandStart())
    async def start(message: Message) -> None:
        text, rows = screen("menu", "", message.from_user.id)
        await message.answer(text, reply_markup=keys(rows))

    @dp.callback_query()
    async def show(query: CallbackQuery) -> None:
        action, _, name = query.data.partition(":")
        if action == "remove":
            db.execute("delete from teas where name = ?", (name,))
            action = "tea"
        elif (action, name) == ("turn", "off"):
            db.execute("insert or ignore into quiet values (?)", (query.from_user.id,))
            action = "bell"
        elif action == "turn":
            db.execute("delete from quiet where person = ?", (query.from_user.id,))
            action = "bell"
        db.commit()
        await query.answer()
        text, rows = screen(action, name, query.from_user.id)
        try:
            await query.bot.edit_message_text(
                text,
                chat_id=query.message.chat.id,
                message_id=query.message.message_id,
                reply_markup=keys(rows),
            )
        except TelegramBadRequest as error:
            if "not modified" not in error.message:
                await query.bot.send_message(query.message.chat.id, text, reply_markup=keys(rows))

    return dp
