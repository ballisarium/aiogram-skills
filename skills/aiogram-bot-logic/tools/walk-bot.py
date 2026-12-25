#!/usr/bin/env python3
"""Walk a bot offline the way an impatient person would and print what they meet.

The walker opens every command, presses every kind of button the bot shows, presses it
twice, goes back, sends /help and a sticker in the middle of a form, returns to old
messages and restarts the bot. It prints a map of the screens it reached, then the places
where a person would get stuck, lose their input or do something twice.

The bot runs offline on a copy of its folder: see ``_offline.py``. Its code does run, so walk
only code you would run anyway. The map shows what the bot shows, so if its database holds
real people's records, walk it with test data.
"""

from __future__ import annotations

import argparse
import asyncio
import contextlib
import io
import itertools
import json
import os
import re
import shutil
import sys
import tempfile
import threading
import time
import traceback
from collections import Counter, defaultdict, deque
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import date, timedelta
from pathlib import Path
from typing import Any

EXIT_OK, EXIT_FINDINGS, EXIT_USAGE, EXIT_NO_AIOGRAM = range(4)

try:
    from aiogram import Router
    from aiogram.dispatcher.event.bases import UNHANDLED
    from aiogram.filters import Command
    from aiogram.methods.base import TelegramMethod
    from aiogram.types import Update

    from _offline import (
        BOT_USER,
        MEDIA,
        TAP,
        CannotWalk,
        Clock,
        Disk,
        Kept,
        Pace,
        Project,
        Refused,
        Stored,
        Telegram,
        blocking_sleep,
        clock,
        follow,
        go_offline,
        measure,
        real_sleep,
        repeat_chance,
    )
except ImportError as exc:
    print(f"Run this with the bot project's Python: {exc}", file=sys.stderr)
    raise SystemExit(EXIT_NO_AIOGRAM) from exc

FIRST = 700_000_001  # the ID of the first person, as long as a real one
PATIENCE = 10.0  # seconds before a handler counts as hung
SLOW = 1.0  # seconds a person watches a spinner before it feels broken
GRACE = 2.0  # seconds for the work that a handler leaves running
LAPS = 5  # how many different actions get a second look at the whole bot
ALIKE = 2  # screens of one kind to open from screens of another kind
TOMORROW = date.today() + timedelta(days=1)
AWKWARD = "Anna_K <3"  # breaks HTML and Markdown that were put together without escaping
GUESSES = (
    *("Anna", "2", "+1 555 010 0199", f"{TOMORROW:%d.%m.%Y}", "18:30", "anna@example.com"),
    AWKWARD,
)
BACK = re.compile(
    r"\b(go back|back|return|назад|вернуться|обратно|zurück|atrás|volver|voltar|retour|indietro"
    r"|wstecz|geri)\b|返回|戻る|뒤로",
    re.IGNORECASE,
)
CANCEL = re.compile(r"cancel|отмен|abbrechen|annul|anuluj|vazgeç|取消", re.IGNORECASE)
TO_MENU = re.compile(r"menu|home|start|main|меню|главн|начал|menü|accueil|inicio", re.IGNORECASE)
EXAMPLE = re.compile(
    r"(?:e\.g\.|for example|example|such as|like|например|пример)[\s,:]+[«“\"'`]?"
    r"([^\n«»“”\"`;()]{2,40}?)[»”\"'`]?(?=\s*(?:[;()»”\"\n]|[.!?](?:\s|$)|$))",
    re.IGNORECASE,
)
SPOKEN_COMMAND = re.compile(r"(?<![\w/@:.<])/([a-z][a-z0-9_]{0,31})\b(?!/)")
START_LINK = re.compile(r"[?&]start=([\w-]{1,64})")
DECORATION = re.compile(r"[✓✔✅☑●🔘•▪·]")
NOTES = re.compile(  # tables, files and lists that grow with every press and should
    r"(?:^|[\W_])(?:logs?|clicks?|audit|analytics|metrics|stats|telemetry)(?:[\W_]|$)",
    re.IGNORECASE,
)
MEDIA_STEPS = ("file", "photo", "sticker")

Identity = tuple[Any, ...]
Memory = tuple[str | None, dict[str, Any]]  # the state of a form and its answers


# --- What a person does and sees -----------------------------------------------------------


@dataclass(frozen=True)
class Step:
    """One thing a person does. ``nth`` tells buttons with the same label apart."""

    kind: str  # "press" a button, tap a "key", "say" a line, send a "file", go on "as" a chat
    text: str = ""
    nth: int = 0
    action: str = field(default="", compare=False)  # what an inline button does, see Button

    def __str__(self) -> str:
        if self.kind in ("press", "key"):
            return f"[{self.text}]"
        if self.kind == "say":
            return self.text if self.is_command else f"“{self.text}”"
        return f"<{self.kind} {self.text}>" if self.text else f"<{self.kind}>"

    @property
    def is_command(self) -> bool:
        return self.kind == "say" and self.text.startswith("/")

    @property
    def is_answer(self) -> bool:
        return self.kind not in ("press", "key", "as") and not self.is_command

    @property
    def causes(self) -> tuple[str, ...]:
        """Buttons that share a label or an action share one finding, and so do attachments."""
        if self.kind in MEDIA_STEPS:
            return ("not text",)
        return without_numbers(str(self)), *([self.action] if self.action else [])


Trail = tuple[Step, ...]


@dataclass(frozen=True)
class Button:
    text: str
    data: str | None = None
    url: str = ""

    @property
    def action(self) -> str:
        """Callback data without its numbers and identifiers: what the button does."""
        if self.data is None:
            return "link"
        return re.sub(r"[^:|/.,;= ]*\d[^:|/.,;= ]*", "#", self.data)


Rows = tuple[tuple[Button, ...], ...]


@dataclass(frozen=True)
class Link:
    """An inline button together with the message it was shown on."""

    message: dict[str, Any]
    data: str | None


@dataclass(frozen=True)
class Screen:
    """What is in front of the person after a step."""

    parts: tuple[tuple[str, Rows], ...] = ()
    keyboard: Rows = ()
    state: str | None = None
    answers: tuple[str, ...] = ()  # names of the answers the form keeps so far

    @property
    def text(self) -> str:
        return "\n".join(text for text, _ in self.parts)

    @property
    def rows(self) -> Rows:
        return tuple(row for _, rows in self.parts for row in rows)

    @property
    def buttons(self) -> list[Button]:
        return [button for row in self.rows for button in row]

    @property
    def keys(self) -> list[str]:
        return [button.text for row in self.keyboard for button in row]

    @property
    def title(self) -> str:
        return first_line(self.text)

    @property
    def place(self) -> str:
        return without_numbers(self.title)

    @property
    def look(self) -> Identity:
        parts = tuple((text, labels(rows)) for text, rows in self.parts)
        return parts, labels(self.keyboard)

    @property
    def menus(self) -> set[Identity]:
        """What makes this screen recognisable whichever choice is marked on it now."""
        found: set[Identity] = set()
        for text, rows in [part for part in self.parts if part[1]] or self.parts:
            buttons = [button for row in rows for button in row]
            found.add((text, *(plain(button.text) for button in buttons)))
            found.add((text, *(button.data for button in buttons)))
            if leads_on(buttons) and not any("#" in button.action for button in buttons):
                found.add((None, *(button.data for button in buttons)))
        return found

    @property
    def progress(self) -> Identity:
        return (self.state, self.answers) if self.state else ()

    @property
    def identity(self) -> Identity:
        return (
            tuple((text, plain(repr(labels(rows)))) for text, rows in self.parts),
            plain(repr(labels(self.keyboard))),
            tuple(button.action for button in self.buttons),
            self.progress,
        )

    @property
    def kind(self) -> Identity:
        """Equal for screens that offer the same actions, such as two product cards."""
        runs = []
        for action, group in itertools.groupby(self.buttons, key=lambda button: button.action):
            alike = [without_numbers(button.text) for button in group]
            runs.append((action, alike[0] if len(alike) == 1 else "…"))
        return tuple(runs), tuple(self.keys), self.progress

    def offers(self, other: Screen) -> bool:
        """Whether this is another version of the same screen, such as a changed setting."""
        actions = [button.action for button in self.buttons]
        return self.place == other.place and actions == [b.action for b in other.buttons]

    def is_beside(self, other: Screen) -> bool:
        """Whether both are one screen: another page, the next item or a changed setting."""
        mine, theirs = ({*(b.action for b in s.buttons), *s.keys} for s in (self, other))
        same_size = len(self.buttons) == len(other.buttons)
        return mine == theirs or (self.place == other.place and same_size)

    @property
    def back(self) -> Step | None:
        """The way back; a button that names the main menu is the last to be taken for it."""
        found = [Step("press", b.text) for b in self.buttons if BACK.search(b.text)]
        found += [Step("key", label) for label in self.keys if BACK.search(label)]
        return min(found, key=lambda step: bool(TO_MENU.search(step.text)), default=None)

    def shows(self, other: Screen) -> bool:
        """Whether the person is where ``other`` was: its message or the same menu again."""
        if self.menus & other.menus:
            return True
        if [button.data for button in self.buttons] == [button.data for button in other.buttons]:
            longer, shorter = sorted((self.text, other.text), key=len, reverse=True)
            if shorter and longer.endswith(shorter):  # the same screen with a note above it
                return True
        same_menu = (self.rows, self.keyboard) == (other.rows, other.keyboard)
        return same_menu and (leads_on(self.buttons) if self.rows else bool(self.keyboard))


def leads_on(buttons: list[Button]) -> bool:
    """Whether they tell this menu from others; [Back] alone is on many different screens."""
    return any(not (BACK.search(b.text) or TO_MENU.search(b.text)) for b in buttons)


def labels(rows: Rows) -> tuple[tuple[str, ...], ...]:
    return tuple(tuple(button.text for button in row) for row in rows)


def plain(text: str) -> str:
    return " ".join(DECORATION.sub(" ", text).split())


def without_numbers(text: str) -> str:
    """The text without its numbers and codes, such as 12 or a1f05."""
    return re.sub(r"\w*\d\w*", "#", text)


def tokens(text: str) -> set[str]:
    return set(re.findall(r"\w+", text.lower()))


def first_line(text: str) -> str:
    head = next((line.strip() for line in text.splitlines() if line.strip()), "(no text)")
    return head if len(head) <= 60 else head[:59] + "…"


@dataclass
class Reaction:
    """What the bot did about one step."""

    fresh: list[dict[str, Any]] = field(default_factory=list)
    elsewhere: list[tuple[Any, dict[str, Any]]] = field(default_factory=list)
    answers: list[tuple[str, float]] = field(default_factory=list)
    failed: list[BaseException] = field(default_factory=list)  # in the work it left running
    unfinished: list[str] = field(default_factory=list)
    deleted: bool = False
    handled: bool = True
    error: str = ""
    place: str = ""
    refused: bool = False  # by the walk itself, so the bot is not to blame

    @property
    def toast(self) -> str:
        return next((text for text, _ in self.answers if text), "")

    @property
    def visible(self) -> bool:
        return bool(self.fresh or self.deleted or self.toast)


class Visit:
    """One person using one fresh copy of the bot."""

    people = itertools.count(FIRST)

    def __init__(self, project: Project, options: argparse.Namespace) -> None:
        self.project, self.disk = project, project.disk
        self.telegram = Telegram(options.file)
        number = options.user or next(self.people)
        self.me = {"id": number, "is_bot": False, "first_name": AWKWARD, "username": "anna_k"}
        self.other = {"id": number + 500_000, "is_bot": False, "first_name": "Boris"}
        if options.language:
            self.me["language_code"] = self.other["language_code"] = options.language
        self.chat = -1_000_000 - number if options.group else number
        self.telegram.about[self.chat] = (
            {"id": self.chat, "type": "supergroup", "title": "Group"}
            if options.group
            else {"id": self.chat, "type": "private", "first_name": "Anna"}
        )
        self.number = "" if options.user else str(number)  # it is new on every visit
        self.ids = {number, self.other["id"], self.chat}
        self.elsewhere: list[tuple[Any, dict[str, Any]]] = []  # what others got from this step
        self.shown: list[int] = []
        self.screen = Screen()
        self.seen: list[Screen] = []  # after every step
        self.pace: Pace | None = None

    async def start(self) -> None:
        self.bot, self.dispatcher = await self.project.build(self.telegram)
        data = {"dispatcher": self.dispatcher, "bots": [self.bot], **self.dispatcher.workflow_data}
        self.data = {**data, "bot": self.bot}
        await self.dispatcher.emit_startup(**self.data)

    async def stop(self) -> None:
        """End the bot as its process would: with its own shutdown, then without its tasks."""
        try:
            await asyncio.wait_for(self.dispatcher.emit_shutdown(**self.data), PATIENCE)
        finally:
            left = asyncio.all_tasks() - {asyncio.current_task()}
            for task in left:
                task.cancel()
            if left:
                await asyncio.wait(left, timeout=1)
            self.disk.restart()

    def stored(self) -> Stored:
        """How much the bot keeps now, in files and in memory."""
        held = self.project.held(self.dispatcher)
        return {**self.disk.stored(), **{name: measure(values) for name, values in held.items()}}

    def numbers(self, stored: Stored | None = None) -> dict[str, tuple[tuple[str, int], ...]]:
        """The quantities it keeps, without the IDs, which are different on every visit."""
        ids = self.ids.union(*self.telegram.chats.values())
        kept = {
            name: tuple(number for number in one.numbers if number[1] not in ids)
            for name, one in (self.stored() if stored is None else stored).items()
        }
        return {name: numbers for name, numbers in kept.items() if numbers}

    def mentions(self, text: str) -> int:
        """How many times the bot keeps this text."""
        held = self.project.held(self.dispatcher)
        return self.disk.mentions(text) + sum(text in v for values in held.values() for v in values)

    async def memory(self) -> Memory:
        if not hasattr(self.dispatcher, "fsm"):
            return None, {}
        fsm, person = self.dispatcher.fsm, int(self.me["id"])
        if (context := fsm.resolve_context(self.bot, self.chat, person)) is None:
            return None, {}
        return await context.get_state(), await context.get_data()

    def messages(self) -> list[dict[str, Any]]:
        chat = self.telegram.chats[self.chat]
        return [chat[message_id] for message_id in self.shown if message_id in chat]

    def find(self, step: Step) -> Link | None:
        found = [
            Link(message, button.data)
            for message in self.messages()
            for row in inline_rows(message)
            for button in row
            if button.text == step.text
        ]
        return found[step.nth] if step.kind == "press" and step.nth < len(found) else None

    async def do(self, step: Step) -> Reaction | None:
        """Take a step; ``None`` means the bot does not offer it now."""
        if step.kind == "press":
            link = self.find(step)
            return await self.press(link) if link and link.data is not None else None
        if step.kind == "as":
            return await self.go_on_as(int(step.text))
        content = self.content(step)
        if content is None:
            return None
        return await self.feed({"message": self.telegram.post(self.chat, content, self.me)})

    def content(self, step: Step) -> dict[str, Any] | None:
        if step.kind == "key":
            keys = itertools.chain.from_iterable(self.telegram.keyboards.get(self.chat, []))
            button = next((key for key in keys if key["text"] == step.text), {})
            if button.get("request_contact"):
                contact = {"phone_number": "+15550100199", "first_name": "Anna"}
                return {"contact": {**contact, "user_id": self.me["id"]}}
            if button.get("request_location"):
                return {"location": {"latitude": 0.0, "longitude": 0.0}}
            wants_more = any(name.startswith(("request_", "web_app")) for name in button)
            return {"text": step.text} if button and not wants_more else None
        if step.kind == "say":
            command = re.match(r"/\S+", step.text)
            entity = {"type": "bot_command", "offset": 0, "length": command.end() if command else 0}
            return {"text": step.text, **({"entities": [entity]} if command else {})}
        if step.kind == "file":
            path = self.telegram.upload
            name, size = (path.name, path.stat().st_size) if path else ("notes.txt", 4)
            return {"document": {**MEDIA["document"], "file_name": name, "file_size": size}}
        return {step.kind: MEDIA[step.kind]}

    async def press(self, link: Link, sender: dict[str, Any] | None = None) -> Reaction:
        query = {
            "id": f"{TAP}{next(self.telegram.ids)}",
            "from": sender or self.me,
            "chat_instance": "walk",
            "message": link.message,
            "data": link.data,
        }
        return await self.feed({"callback_query": query})

    async def feed(self, content: dict[str, Any]) -> Reaction:
        telegram, reaction, mark = self.telegram, Reaction(), len(self.telegram.log)
        watch = Clock(self.pace)
        token = clock.set(watch)
        payload = {"update_id": next(telegram.ids), **content}
        try:
            update = Update.model_validate(payload, context={"bot": self.bot})
            handling = self.dispatcher.feed_update(self.bot, update)
            result = await asyncio.wait_for(handling, PATIENCE)
            if isinstance(result, TelegramMethod):
                await self.bot(result)
            reaction.handled = result is not UNHANDLED
            await self.let_finish(watch, reaction)
        except TimeoutError:
            reaction.error = f"no reply in {PATIENCE:.0f} s"
        except Exception as exc:  # a crash is a finding, the walk goes on
            reaction.error, reaction.place = describe(exc)
            reaction.refused = isinstance(exc, Refused)
        finally:
            clock.reset(token)
            if self.pace:
                self.pace.leave()
        query = content.get("callback_query", {}).get("id")
        entries = telegram.log[mark:]
        reaction.answers = [e[2:] for e in entries if e[0] == "answer" and e[1] == query]
        for entry in dict.fromkeys(entries):
            if entry[0] == "delete":
                reaction.deleted = reaction.deleted or entry[1] == self.chat
            elif entry[0] == "show" and (message := telegram.chats[entry[1]].get(entry[2])):
                if entry[1] == self.chat:
                    reaction.fresh.append(message)
                else:
                    reaction.elsewhere.append((entry[1], message))
        if reaction.fresh:
            self.shown = [message["message_id"] for message in reaction.fresh]
        self.elsewhere = reaction.elsewhere
        await self.look()
        return reaction

    async def let_finish(self, watch: Clock, reaction: Reaction) -> None:
        """Wait for the work the handler has left running, but only once for an endless one."""
        for _ in range(20):
            await real_sleep(0)
        endless = self.project.endless
        names = {task: getattr(task.get_coro(), "__qualname__", "a task") for task in watch.tasks}
        if left := [task for task in names if not task.done() and names[task] not in endless]:
            await asyncio.wait(left, timeout=GRACE)
        for task, name in names.items():
            if not task.done():
                endless.add(name)
                reaction.unfinished.append(name)
            elif not task.cancelled() and task._log_traceback and (error := task.exception()):
                reaction.failed.append(error)  # nobody has asked how it ended

    async def look(self) -> None:
        keyboard = self.telegram.keyboards.get(self.chat, [])
        state, data = await self.memory()
        self.screen = Screen(
            tuple((self.steady(body_of(m)), inline_rows(m)) for m in self.messages()),
            tuple(tuple(Button(key["text"]) for key in row) for row in keyboard),
            state,
            tuple(sorted(name for name, value in data.items() if value is not None)),
        )
        self.seen.append(self.screen)

    def steady(self, text: str) -> str:
        """The text with the same user ID on every visit, for bots that show it."""
        return text.replace(self.number, str(FIRST)) if self.number else text

    async def go_on_as(self, chat: int) -> Reaction | None:
        """Take the phone of the person in this chat, who has just got one message or more."""
        messages = [message for place, message in self.elsewhere if place == chat]
        if not messages:
            return None
        self.me, self.chat = {"id": chat, "is_bot": False, "first_name": "Owner"}, chat
        self.ids.add(chat)
        self.shown = [message["message_id"] for message in messages]
        await self.look()
        return Reaction(fresh=messages)

    def chat_view(self) -> dict[int, str]:
        """Every message of the bot in this chat, to compare before and after."""
        chat = self.telegram.chats[self.chat].items()
        return {
            message_id: body_of(message) + repr(message.get("reply_markup"))
            for message_id, message in chat
            if message["from"] is BOT_USER
        }

    def sent_elsewhere(self) -> int:
        return sum(1 for entry in self.telegram.log if entry[0] == "show" and entry[1] != self.chat)


def inline_rows(message: dict[str, Any]) -> Rows:
    rows = message.get("reply_markup", {}).get("inline_keyboard", [])
    return tuple(
        tuple(Button(b["text"], b.get("callback_data"), b.get("url", "")) for b in row)
        for row in rows
    )


def body_of(message: dict[str, Any]) -> str:
    if "text" in message:
        return str(message["text"])
    kind = next((key for key in MEDIA if key in message), "message")
    name = message[kind].get("file_name", "") if kind == "document" else ""
    return f"<{f'{kind} {name}'.strip()}> {message.get('caption', '')}".strip()


def project_line(frames: traceback.StackSummary) -> str:
    """The last line of the project among these calls."""
    root, place = str(Path.cwd()), ""
    for frame in frames:
        if frame.filename.startswith(root):
            place = f"{Path(frame.filename).relative_to(root).as_posix()}:{frame.lineno}"
    return place


def watch_for_hanging(walk: Walk, thread: int) -> None:
    """A bot that blocks its event loop would stop the walk, too: say where, and give up."""
    seen, since = -1, 0
    while since < 3 * PATIENCE:
        blocking_sleep(1)
        since = since + 1 if seen == walk.steps else 0
        seen = walk.steps
    place = project_line(traceback.extract_stack(sys._current_frames()[thread]))
    print(f"the bot blocks its event loop at {place or 'an unknown place'}", file=sys.stderr)
    sys.stderr.flush()
    shutil.rmtree(walk.disk.folder, ignore_errors=True)
    os._exit(EXIT_USAGE)


def describe(exc: BaseException) -> tuple[str, str]:
    """Name the failure and the last line of the project it came from."""
    place = project_line(traceback.extract_tb(exc.__traceback__))
    message = " ".join(str(exc).split()).replace("Telegram server says - ", "")
    message = message.partition(": specified new message content")[0]
    return f"{type(exc).__name__}: {message[:200]}", place


def grown(before: Stored, after: Stored) -> list[str]:
    """Tables and files that hold more records than before."""
    return [name for name, kept in after.items() if kept.size > before.get(name, Kept()).size]


def other_numbers(
    before: dict[str, tuple[tuple[str, int], ...]], after: dict[str, tuple[tuple[str, int], ...]]
) -> dict[str, str]:
    """Name the quantities that are not the same, such as “2 instead of 1 in orders.pieces”."""
    found: dict[str, str] = {}
    for name in sorted(before.keys() & after.keys()):
        old, new = Counter(before[name]), Counter(after[name])
        for place, value in sorted((new - old).elements()):
            was = [number for column, number in (old - new).elements() if column == place]
            if was:
                where = ".".join([name, *(part for part in place.split(".") if part not in "#")])
                found.setdefault(where, f"{value} instead of {was[0]} in {where}")
    return found


def lost_answers(before: dict[str, Any], after: dict[str, Any]) -> list[str]:
    return [name for name, value in before.items() if value and after.get(name) is None]


def words(text: str) -> set[str]:
    """The words by their beginnings, so that “booked” and “booking” are about the same thing."""
    return {word[:5] for word in re.findall(r"[^\W\d_]{3,}", text.lower())}


def takes_for_another(item: Step, listed: Screen, right: Screen, opened: Screen) -> bool:
    """Whether the card shows another item of the list and not the pressed one."""
    alike = [button for button in listed.buttons if button.action == item.action]
    others = [tokens(button.text) for button in alike if button.text != item.text]
    own = tokens(item.text).difference(*others) & tokens(right.text)
    seen = tokens(opened.text) - tokens(right.text)
    is_list = any(button.action == item.action for button in opened.buttons)
    strange = any(other - tokens(item.text) & seen for other in others)
    return bool(own) and not own & tokens(opened.text) and strange and not is_list


def news(before: Screen, after: Screen) -> str:
    """The first thing that differs, because titles often stay the same."""
    old = {*before.text.splitlines(), *(b.text for b in before.buttons), *before.keys}
    for line in after.text.splitlines():
        if line.strip() and line not in old:
            return f"“{first_line(line)}”"
    fresh = (label for label in [*(b.text for b in after.buttons), *after.keys] if label not in old)
    return next((f"[{label}]" for label in fresh), f"“{after.title}”")


# --- The walk ------------------------------------------------------------------------------


@dataclass
class Door:
    """A step taken from a screen and where it led."""

    step: Step
    to: int | None = None
    alike: bool = False  # ``to`` is a screen of the same kind, not this very one
    note: str = ""
    refused: bool = False  # an answer the form did not accept
    closed: bool = False  # the message or keyboard with this button is gone
    beyond: bool = False  # it leads to a screen for which the map has no room
    moved: bool = False  # a message appeared or changed, not only a notice
    saved: bool = False  # the step changed what the bot stores
    screen: Screen = field(default_factory=Screen)

    @property
    def offered(self) -> bool:
        """The screen shows it: a button, a key or a command in the text, which can be tapped."""
        return not self.step.is_answer


@dataclass
class Node:
    number: int
    trail: Trail
    screen: Screen
    after: str = ""  # the action without which this screen does not appear
    home: bool = False  # a command opens it, so nobody can be lost there
    explored: bool = False
    doors: list[Door] = field(default_factory=list)


@dataclass(eq=False)
class Finding:
    level: str  # FAIL is wrong for any bot, LOOK needs a decision, NOTE is a limit of the walk
    code: str
    text: str
    places: list[str] = field(default_factory=list)
    more: int = 0

    def __str__(self) -> str:
        files: dict[str, list[str]] = defaultdict(list)
        for name, _, line in (place.rpartition(":") for place in self.places):
            files[name].append(line)
        places = "; ".join(f"{name}:{', '.join(lines)}" for name, lines in files.items())
        places = f" ({places})" if places else ""
        more = f" (and {self.more} more like it)" if self.more else ""
        return f"{self.level}  {self.code}: {self.text}{places}{more}"


class Walk:
    def __init__(self, project: Project, options: argparse.Namespace) -> None:
        self.project, self.disk, self.options = project, project.disk, options
        self.nodes: list[Node] = []
        self.known: dict[Identity, Node] = {}
        self.pairs: Counter[Identity] = Counter()
        self.queue: deque[Node] = deque()
        self.examined: Counter[Identity] = Counter()
        self.commands: list[str] = []
        self.openings: list[Step] = []
        self.effects: dict[tuple[int, str], Trail] = {}
        self.findings: dict[tuple[str, str], Finding] = {}
        self.guest: Visit | None = None
        self.logs: dict[str, bool] = {}
        self.logs_commands = False
        self.steps = 0
        self.deadline = time.monotonic() + options.seconds
        self.cut = ""

    async def run(self) -> None:
        scout = await self.visit(())
        assert scout is not None
        self.commands = [*known_commands(scout.dispatcher), *scout.telegram.commands]
        texts = ["/start", *(f"/{name}" for name in self.commands), *(self.options.open or ())]
        self.openings = [Step("say", text) for text in dict.fromkeys(texts)]
        unasked = [Step("say", text) for text in self.options.type or ()]
        if not self.options.group:
            unasked += [Step("say", "hello"), Step("file"), Step("photo")]
        for step in [*self.openings, *unasked]:
            if not self.nodes or not self.is_late():
                await self.take(None, step)
        await self.explore()
        done: set[str] = set()
        while (left := [key for key in self.effects if key[1] not in done]) and len(done) < LAPS:
            done.add(min(left)[1])
            await self.second_lap(self.effects[min(left)])
            await self.explore()
        if not self.is_late():
            await self.old_version()
        await self.end_visit()
        self.read_map()
        closed = [node for node in self.nodes if not node.explored and self.is_new(node)]
        if closed and not self.cut:
            self.cut = f"the buttons of {len(closed)} were not pressed; raise --depth for them"

    async def explore(self) -> None:
        while self.queue:
            if self.is_late():
                return
            node = self.queue.popleft()
            for step in self.choices(node.screen):
                if self.is_late():
                    return
                await self.take(node, step)
            node.explored = not any(door.beyond for door in node.doors)
            self.examined[node.screen.kind] += 1
            if self.examined[node.screen.kind] <= ALIKE:
                await self.come_back_later(node)
            if self.examined[node.screen.kind] == 1 and node.screen.state:
                await self.interrupt(node)

    def is_new(self, node: Node) -> bool:
        """Whether nothing is known about the buttons of this screen or of one like it."""
        return node.screen.kind not in self.examined and bool(self.choices(node.screen))

    def is_late(self) -> bool:
        late: bool = time.monotonic() > self.deadline
        if late:
            self.cut = f"stopped after {self.options.seconds} s; raise --seconds for more"
        return late

    async def visit(self, trail: Trail) -> Visit | None:
        """Send a new person along a known trail."""
        await self.end_visit()
        self.disk.reset()
        repeat_chance()
        self.guest = visit = Visit(self.project, self.options)
        await visit.start()
        for step in trail:
            self.steps += 1
            reaction = await visit.do(step)
            if reaction is None or reaction.error:
                return None
        return visit

    async def end_visit(self) -> None:
        guest, self.guest = self.guest, None
        try:
            if guest:
                await guest.stop()
        except Exception as exc:
            error, place = describe(exc)
            text = f"the bot does not stop cleanly: {error}"
            self.report("LOOK", "shutdown", text, "shutdown", place=place)

    # Finding the way

    def choices(self, screen: Screen) -> list[Step]:
        """Everything the screen invites the person to do; two of each kind are enough."""
        steps: list[Step] = []
        alike: dict[Any, list[Step]] = defaultdict(list)
        seen: Counter[str] = Counter()
        for button in screen.buttons:
            step = Step("press", button.text, seen[button.text], button.action)
            seen[button.text] += 1
            alike[button.action if "#" in button.action else step].append(step)
        for group in alike.values():
            steps += group if len(group) < 3 else [group[0], group[-1]]
        steps += [Step("key", label) for label in screen.keys]
        steps += [Step("say", f"/{name}") for name in SPOKEN_COMMAND.findall(screen.text)]
        links = "\n".join([screen.text, *(button.url for button in screen.buttons)])
        steps += [Step("say", f"/start {code}") for code in START_LINK.findall(links)]
        if screen.state:
            shown = [found.strip() for found in EXAMPLE.findall(screen.text)]
            steps += [Step("say", text) for text in (*shown, *(self.options.type or ()), *GUESSES)]
            steps += [Step("file"), Step("photo")]
        return list(dict.fromkeys(steps))

    def place(self, trail: Trail, screen: Screen, source: Node | None, after: str = "") -> Door:
        """Find the screen on the map or add it, unless enough of its kind are there."""
        if node := self.known.get(screen.identity):
            return Door(trail[-1], node.number)
        step, versions = trail[-1], [node for node in self.nodes if node.screen.offers(screen)]
        twins = [node for node in self.nodes if node.screen.kind == screen.kind]
        pair = (source.screen.kind if source else step, screen.kind)
        enough = self.pairs[pair] >= ALIKE
        if versions and (after or source in versions):  # a setting changed on the same screen
            if after or enough or len(versions) > ALIKE:
                return Door(step, versions[0].number, note="changes this screen")
        elif (
            twins
            and (screen.buttons or screen.keys or screen.state)
            and (step.is_answer or ("#" in step.action and enough))
        ):
            return Door(step, twins[0].number, alike=True)
        older = [node for node in self.nodes if node.screen.title == screen.title]
        if older and len(trail) > len(older[0].trail):  # the same list with other contents
            causes = [n for n, taken in enumerate(trail, 1) if not BACK.search(taken.text)]
            self.note_effect(trail[: causes[-1]], rank=2)
        if len(self.nodes) >= self.options.screens:
            self.cut = f"stopped at {self.options.screens} screens; raise --screens for more"
            return Door(trail[-1], beyond=True, note="leads to a screen that is not on the map")
        self.pairs[pair] += 1
        node = Node(len(self.nodes) + 1, trail, screen, after or (source.after if source else ""))
        node.home = len(trail) == 1 and screen.state is None
        self.nodes.append(node)
        self.known[screen.identity] = node
        anew = node.after or any(one.kind == "as" for one in trail)  # the way begins once more
        if len(trail) < self.options.depth * (2 if anew else 1):
            self.queue.append(node)
        return Door(trail[-1], node.number)

    async def take(self, node: Node | None, step: Step) -> None:
        """Take one step from a known screen and judge everything around it."""
        trail = node.trail if node else ()
        doors = node.doors if node else []
        if (visit := await self.visit(trail)) is None:
            return
        before, memory, stored = visit.screen, await visit.memory(), visit.stored()
        link, mentioned = visit.find(step), visit.mentions(step.text) if node is None else 0
        waiting = visit.disk.waiting()
        self.steps += 1
        reaction = await visit.do(step)
        if reaction is None:
            doors.append(Door(step, note="not walked"))
            return
        if node is None and not reaction.handled and not reaction.error:
            if step.text == "/start" and not self.options.group:
                self.report("LOOK", "no-start", "/start gets no reply, but Telegram sends it first")
            return
        where = f"{step} on {self.name(before)}" if node else f"{step}"
        if not self.manners(where, step, reaction):
            doors.append(Door(step, note="fails"))
            return
        pairs = itertools.zip_longest(visit.disk.waiting(), waiting, fillvalue=0)
        if any(now > earlier for now, earlier in pairs):
            text = f"{where}: a change of the database is not committed, so a crash loses it"
            self.report("FAIL", "not-saved", text, "not-saved")
        if node is None and step.is_command and visit.mentions(step.text) > mentioned:
            self.logs_commands = True
        after, changed = visit.screen, visit.stored() != stored
        if before.state and step.is_answer and memory == await visit.memory():
            note = f"“{after.title}”" if reaction.visible else "no reply"
            doors.append(Door(step, note=note, refused=True, screen=after))
            return
        if CANCEL.search(step.text):
            self.still_there(where, step, memory, await visit.memory())
        door = self.place((*trail, step), after, node) if reaction.fresh else Door(step)
        if node and not reaction.fresh:
            door.to = node.number
        elif node and door.to == node.number and after.look != before.look:
            door.note = "changes this screen"
        door.screen, door.moved, door.saved = after, bool(reaction.fresh), changed
        if link:
            message = visit.telegram.chats[visit.chat].get(link.message["message_id"])
            door.closed = message is None or inline_rows(message) != inline_rows(link.message)
        elif step.kind == "key":
            door.closed = before.keyboard != after.keyboard
        doors.append(door)
        if changed or (before.state and not after.state):  # saved something or finished a form
            self.note_effect((*trail, step), rank=0 if changed else 1)
        if link:
            await self.press_again(where, (*trail, step), visit, link, stored, reaction)
            if visit.chat < 0:
                await self.stranger(trail, step, where)
        if node and reaction.fresh and after.back and not BACK.search(step.text):
            await self.way_back(node, step, changed)
        notes = [door.note] if door.note else []
        notes += [f"says “{reaction.toast}”"] if reaction.toast else []
        for chat, told in reaction.elsewhere:
            seen = await self.other_side((*trail, step), chat) if inline_rows(told) else None
            arrow = f" → {seen}" if seen else ""
            sent = f"sends “{first_line(body_of(told))}” to chat {chat}{arrow}"
            notes.append(visit.steady(sent))
        door.note = ", ".join(notes)

    async def other_side(self, trail: Trail, chat: Any) -> int | None:
        """The person in another chat, such as the owner, has buttons to press as well."""
        if not isinstance(chat, int) or chat < 0 or any(step.kind == "as" for step in trail):
            return None
        trail = (*trail, Step("as", str(chat)))
        visit = await self.visit(trail)
        return self.place(trail, visit.screen, None).to if visit else None

    def note_effect(self, trail: Trail, rank: int) -> None:
        """Remember an action that may change other screens; the surest ones come first."""
        if trail[-1].text != "/start" and trail[-1].kind != "as":
            name = "answer" if trail[-1].is_answer else trail[-1].causes[-1]
            self.effects.setdefault((rank, name), trail)

    async def second_lap(self, trail: Trail) -> None:
        """Open everything again after an action: lists may have changed because of it."""
        routes: deque[Trail] = deque((opening,) for opening in self.openings)
        seen: set[int] = set()
        while routes and not self.is_late():
            route = routes.popleft()
            if (visit := await self.visit((*trail, *route))) is None or not visit.screen.parts:
                continue
            if len(route) < 3:
                await self.changed_list(trail, route, visit.screen)
            node = self.known.get(visit.screen.identity)
            if node and len(route) == 1:
                node.home = visit.screen.state is None
            if node is None:
                door = self.place((*trail, *route), visit.screen, None, after=str(trail[-1]))
                if door.to and not door.alike and len(route) == 1:
                    self.nodes[door.to - 1].home = visit.screen.state is None
            elif node.number not in seen and len(route) < 3:
                seen.add(node.number)
                steps = [
                    step for step in self.choices(node.screen) if step.kind in ("press", "key")
                ]
                routes += [(*route, step) for step in steps]

    # Judging one step

    def name(self, screen: Screen) -> str:
        node = self.known.get(screen.identity)
        return f"{node.number} “{screen.title}”" if node else f"“{screen.title}”"

    def report(self, level: str, code: str, text: str, *causes: str, place: str = "") -> None:
        """Keep one finding for each cause and count the rest."""
        keys = [(code, cause) for cause in causes or (text,)]
        finding = next((self.findings[key] for key in keys if key in self.findings), None)
        if finding is None:
            finding = Finding(level, code, text)
        else:
            finding.more += 1
        self.findings.update(dict.fromkeys(keys, finding))
        if place and place not in finding.places:
            finding.places.append(place)

    def manners(self, where: str, step: Step, reaction: Reaction, repeated: bool = False) -> bool:
        """Every step deserves a visible reply, and every press one prompt answer."""
        for exc in reaction.failed:
            error, place = describe(exc)
            text = f"{where}: the work it leaves running fails: {error}"
            level = "NOTE" if isinstance(exc, Refused) else "FAIL"
            self.report(level, "crash", text, error, place=place)
        for name in reaction.unfinished:
            text = f"{where}: {name} still runs after the reply, so its end was not checked"
            self.report("NOTE", "not-finished", text, name)
        if reaction.error:
            level, code = ("NOTE", "not-walked") if reaction.refused else ("FAIL", "crash")
            text = f"{where}: {reaction.error}"
            unescaped = "can't parse entities" in reaction.error  # one line, many wrong characters
            cause = reaction.place if unescaped and reaction.place else reaction.error
            self.report(level, code, text, cause, place=reaction.place)
            return False
        if step.kind == "press":
            if not reaction.answers:
                self.report(
                    "FAIL", "spinner", f"{where}: the press is never answered", *step.causes
                )
                return True
            if len(reaction.answers) > 1:
                text = f"{where}: the press is answered {len(reaction.answers)} times"
                self.report("FAIL", "answered-twice", text, "twice")
            if (delay := reaction.answers[0][1]) > SLOW:
                text = f"{where}: the press is answered only after {delay:.0f} s"
                self.report("FAIL", "spinner", text, *step.causes)
        decoration = step.kind == "press" and (
            DECORATION.search(step.text) or not re.search(r"[^\W\d_]", step.text)
        )
        if not (reaction.visible or reaction.elsewhere or repeated or decoration):
            self.report("FAIL", "silence", f"{where}: nothing visible happens", *step.causes)
        return True

    def still_there(self, where: str, step: Step, before: Memory, after: Memory) -> None:
        if before[0] and before == after:
            text = f"{where}: the form goes on as before"
            self.report("FAIL", "cancel-fails", text, *step.causes)

    async def press_again(
        self, where: str, trail: Trail, visit: Visit, link: Link, stored: Stored, first: Reaction
    ) -> None:
        """People press twice when nothing seems to happen; the effect must not double."""
        step, once, screen = trail[-1], visit.stored(), visit.screen
        same = [button for button in screen.buttons if button.data == link.data]
        offered = bool(same) or visit.find(step) is not None  # so a second press is a new action
        added, sent, numbers = grown(stored, once), visit.sent_elsewhere(), visit.numbers()
        counts = other_numbers(visit.numbers(stored), numbers)
        self.steps += 1
        second = await visit.press(link)
        polite = self.manners(f"{where}, pressed twice", step, second, repeated=True)
        shown, now = visit.screen, visit.stored()
        twice = ", ".join(other_numbers(numbers, visit.numbers()).values())
        again, effect = [n for n in await self.repeated(once, now, trail) if n in added], ""
        if again and set(added) - set(grown(once, now)):  # it knows the press, but notes it again
            text = f"{where}: a second press adds to {again[0]} again. Is that a log?"
            self.report("LOOK", "second-press", text, again[0])
            self.logs.update(dict.fromkeys(again, True))
        elif again:
            effect = f"adds to {again[0]}"
        elif second.elsewhere:
            chat_id, message = second.elsewhere[0]
            effect = visit.steady(f"sends “{first_line(body_of(message))}” to chat {chat_id}")
        acts = bool(added or first.elsewhere)
        said = tokens(f"{shown.text} {second.toast}")
        if effect and offered:
            self.report("LOOK", "second-press", f"{where}: every press {effect}", *step.causes)
        elif effect:
            text = f"{where}: a second press {effect} again"
            self.report("FAIL", "done-twice", text, *step.causes)
        elif polite and shown.look != screen.look and not (acts and tokens(screen.text) <= said):
            text = f"{where}: a second press changes the screen again, to {news(screen, shown)}"
            self.report("LOOK", "second-press", text, *step.causes)
        elif twice and not offered:
            text = f"{where}: a second press changes the data again, {twice}"
            self.report("LOOK", "second-press", text, *step.causes)
        if effect or twice:
            return
        if acts or counts:
            await self.race(where, trail, once, sent, numbers)
        if acts:
            await self.lose_reply(where, trail, once, screen)

    async def repeated(self, once: Stored, now: Stored, trail: Trail) -> list[str]:
        """What has grown once more, without the logs, which note every press."""
        names = [name for name in grown(once, now) if not NOTES.search(name)]
        if any(name not in self.logs for name in names):
            visit = await self.visit(trail[:-1])
            if visit and (link := visit.find(trail[-1])):
                stored = visit.stored()
                await visit.press(Link(link.message, "a button that does not exist"))
                noted = grown(stored, visit.stored())
                self.logs.update({name: name in noted for name in names})
        return [name for name in names if not self.logs.get(name)]

    async def race(
        self, where: str, trail: Trail, once: Stored, sent: int, numbers: dict[str, Any]
    ) -> None:
        """Two presses that arrive together run at the same time under polling."""
        visit = await self.visit(trail[:-1])
        link = visit.find(trail[-1]) if visit else None
        if visit is None or link is None:
            return
        visit.pace = Pace()
        reactions = await asyncio.gather(visit.press(link), visit.press(link))
        for reaction in reactions:
            self.manners(f"{where}, two quick presses", trail[-1], reaction, repeated=True)
        now, told = visit.stored(), visit.sent_elsewhere() > sent
        counted, effect = other_numbers(numbers, visit.numbers()), ""
        if again := await self.repeated(once, now, trail):
            effect = f"add to {again[0]} twice"
        elif told:
            effect = "send the message to another chat twice"
        elif counted and (visit := await self.visit(trail)):
            usual = other_numbers(numbers, visit.numbers())  # what differs after one press as well
            effect = next((f"leave {text}" for at, text in counted.items() if at not in usual), "")
        if effect:
            text = f"{where}: two quick presses {effect}"
            self.report("FAIL", "done-twice", text, *trail[-1].causes)

    async def lose_reply(self, where: str, trail: Trail, once: Stored, receipt: Screen) -> None:
        """The work was done but the reply did not arrive, so the person presses again."""
        visit = await self.visit(trail[:-1])
        link = visit.find(trail[-1]) if visit else None
        if visit is None or link is None:
            return
        stored, before = visit.stored(), visit.screen
        lost: list[Any] = []

        def lose(chat: Any) -> bool:
            if chat == visit.chat and (lost or visit.stored() != stored):
                lost.append(chat)
            return bool(lost) and chat == visit.chat

        visit.telegram.lose_reply = lose
        await visit.press(link)
        visit.telegram.lose_reply = lambda chat: False
        if not lost or visit.screen.look != before.look:  # they see the result anyway
            return
        reaction = await visit.press(link)
        shown, now = visit.screen, visit.stored()
        if again := await self.repeated(once, now, trail):
            text = f"{where}: if the reply gets lost, the next press adds to {again[0]} again"
            self.report("FAIL", "done-twice", text, *trail[-1].causes)
        elif self.manners(f"{where}, pressed again after a lost reply", trail[-1], reaction):
            said, seen = words(receipt.text), words(f"{shown.text} {reaction.toast}")
            if len(said & seen) * 2 < len(said):  # another text about the same thing is fine
                text = f"{where}: if “{receipt.title}” gets lost, the next press shows "
                text += news(receipt, shown)
                self.report("LOOK", "lost-reply", text, *trail[-1].causes)

    async def way_back(self, node: Node, step: Step, changed: bool) -> None:
        """Back has to open the screen the person came from, not a similar one."""
        visit = await self.visit((*node.trail, step))
        if visit is None:
            return
        *earlier, before, after = visit.seen
        if after.back is None or any(after.shows(screen) for screen in earlier):
            return  # [Keep it] and the like lead back themselves
        reaction = await visit.do(after.back)
        if reaction is None or reaction.error:
            return
        came_to = visit.screen
        dropped = {*before.answers} & {*after.answers} - {*came_to.answers}
        been_there = came_to.progress in [screen.progress for screen in earlier]
        if before.state and came_to.state and dropped and not been_there:
            text = f"{after.back} on {self.name(after)} drops the answers: "
            text += ", ".join(sorted(dropped))
            self.report("LOOK", "back-loses-answers", text, repr((after.state, came_to.state)))
        if before.state and after.state and came_to.state not in (None, after.state):
            return  # a form skips the questions that are answered already
        same_list = came_to.place == before.place  # but another page, or it has changed
        if came_to.shows(before) or (same_list and changed):
            return
        in_menu = not same_list and await self.is_menu(visit, came_to)
        if in_menu and (changed or TO_MENU.search(after.back.text)):
            return  # the work is over, or the button says where it leads
        if in_menu and await self.opens(visit, after):
            return  # it was a shortcut to a section of the main menu
        parent = await self.parent(node, step, before.back) if before.back else None
        if parent and (came_to.shows(parent) or came_to.title == parent.title):
            visit = await self.visit((*node.trail, step))
            if changed or before.is_beside(after) or (visit and await self.opens(visit, before)):
                return  # both screens hang under it
        self.report(
            "FAIL",
            "wrong-way-back",
            f"{step} on {self.name(node.screen)} opens {self.name(after)}, "
            f"but {after.back} there leads to {self.name(came_to)}",
            repr((step.causes[-1], before.kind, came_to.title)),
        )

    async def is_menu(self, visit: Visit, screen: Screen) -> bool:
        """Whether a command opens this very screen now, so that nobody can be lost on it."""
        for opening in self.openings:
            if await visit.do(opening) and visit.screen.shows(screen):
                return True
        return False

    async def opens(self, visit: Visit, wanted: Screen) -> bool:
        """Whether a button or key in front of the person leads to this screen."""
        steps = [step for step in self.choices(visit.screen) if step.kind in ("press", "key")]
        for step, link in [(s, visit.find(s)) for s in steps if not BACK.search(s.text)]:
            if link and link.data is None:
                continue
            if await (visit.press(link) if link else visit.do(step)) and visit.screen.shows(wanted):
                return True
        return False

    async def parent(self, node: Node, step: Step, back: Step) -> Screen | None:
        """Where Back on the screen before leads after the step."""
        visit = await self.visit(node.trail)
        if visit is None:
            return None
        link = visit.find(back)
        await visit.do(step)
        reaction = await visit.press(link) if link else await visit.do(back)
        return visit.screen if reaction and not reaction.error else None

    async def stranger(self, trail: Trail, step: Step, where: str) -> None:
        """In a group anyone can press; one person's data must stay theirs."""
        visit = await self.visit(trail)
        link = visit.find(step) if visit else None
        if visit is None or link is None:
            return
        stored, before = visit.stored(), (visit.chat_view(), await visit.memory())
        reaction = await visit.press(link, visit.other)
        self.manners(f"{where}, pressed by another member", step, reaction, repeated=True)
        if visit.stored() != stored:
            text = f"{where}: another member's press on this menu saves something too"
            self.report("LOOK", "stranger", text, "saves")
        elif before != (visit.chat_view(), await visit.memory()):
            text = f"{where}: another member's press works on this menu too"
            self.report("LOOK", "stranger", text, "redraws")

    # Judging a screen

    async def come_back_later(self, node: Node) -> None:
        """Old messages stay on the phone: press them after /start, a restart and weeks later."""
        actions = {button.text: button.action for button in node.screen.buttons}
        doors = [door for door in node.doors if door.step.kind == "press" and door.to]
        chosen = {actions[door.step.text]: door for door in reversed(doors)}
        for number, door in enumerate(list(chosen.values())[:4]):
            where = f"{door.step} on {self.name(node.screen)}"
            visit = await self.visit(node.trail)
            link = visit.find(door.step) if visit else None
            if visit is None or link is None:
                continue
            await visit.do(self.openings[0])
            reaction = await visit.press(link)
            kept = self.manners(f"{where}, pressed after a new /start", door.step, reaction)
            simple = door.moved and node.screen.state is None
            if kept and simple and not visit.screen.shows(door.screen):
                now = f"opens “{visit.screen.title}”" if reaction.fresh else "does not"
                text = f"{where} opens “{door.screen.title}”, but after a new /start it {now}"
                self.report("LOOK", "old-menu", text, *door.step.causes)
            visit = await self.visit(node.trail) if number == 0 else None
            if visit and (link := visit.find(door.step)):
                await self.end_visit()
                try:
                    await visit.start()
                except Exception as exc:
                    error, place = describe(exc)
                    text = f"the bot does not start a second time: {error}"
                    self.report("FAIL", "restart", text, "restart", place=place)
                    continue
                self.guest = visit
                reaction = await visit.press(link)
                self.manners(f"{where}, pressed after a restart", door.step, reaction)
                gone = {key: link.message[key] for key in ("message_id", "chat")}
                reaction = await visit.press(Link({**gone, "date": 0}, link.data))
                if reaction.error:
                    text = f"{where}, on a message too old to edit: {reaction.error}"
                    self.report("LOOK", "old-message", text, reaction.error, place=reaction.place)

    async def old_version(self) -> None:
        """After an update of the bot, buttons it no longer knows are still in the chats."""
        steps = {node.trail: node.screen.buttons for node in self.nodes}
        found = ((trail, b) for trail, buttons in steps.items() for b in buttons if b.data)
        trail, button = next(found, ((), None))
        if button is None or (visit := await self.visit(trail)) is None:
            return
        if link := visit.find(Step("press", button.text)):
            reaction = await visit.press(Link(link.message, "from an earlier version"))
            if reaction.error or not reaction.answers:
                text = reaction.error or "it is never answered"
                text = f"a button that the bot no longer knows, left by an earlier version: {text}"
                self.report("LOOK", "retired-button", text, place=reaction.place)

    async def changed_list(self, trail: Trail, route: Trail, now: Screen) -> None:
        """A list is open while something elsewhere changes it: its old buttons must stay true."""
        action = trail[-1]
        visit = await self.visit((*trail[:-1], *route)) if action.kind == "press" else None
        if visit is None or visit.screen.look == now.look or visit.screen.state:
            return
        listed = visit.screen
        items = [step for step in self.choices(listed) if step.kind == "press"]
        for item in [step for step in items if not BACK.search(step.text)][:4]:
            fresh = await self.visit((*trail[:-1], *route, item))
            visit = await self.visit(trail[:-1])
            link = visit.find(action) if visit else None
            if fresh is None or visit is None or link is None:
                continue
            for step in route:
                await visit.do(step)
            if (old := visit.find(item)) is None:
                continue
            await visit.press(link)
            reaction = await visit.press(old)
            where = f"{item} on an open “{listed.title}” after {action} elsewhere"
            if not self.manners(where, item, reaction):
                continue
            if not reaction.fresh:
                text = f"{where} only says “{reaction.toast}”"
                self.report("LOOK", "dead-button", text, repr((str(action), listed.place)))
            elif takes_for_another(item, listed, fresh.screen, visit.screen):
                text = f"{where} opens “{visit.screen.title}”, not “{fresh.screen.title}”"
                self.report("FAIL", "wrong-item", text, repr((str(action), listed.place)))

    async def interrupt(self, node: Node) -> None:
        """In the middle of a form people send commands and stickers."""
        name = self.name(node.screen)
        ways = [door for door in node.doors if door.offered and (door.to or door.beyond)]
        leaves = any(not door.screen.state for door in ways)
        known = ["start", *self.commands, *SPOKEN_COMMAND.findall(node.screen.text)]
        for command in dict.fromkeys([*known, "help", "cancel"]):
            step = Step("say", f"/{command}")
            if (visit := await self.visit(node.trail)) is None:
                return
            memory, mentioned = await visit.memory(), visit.mentions(step.text)
            reaction = await visit.do(step)
            if reaction is None or not (reaction.visible or command in known):
                continue
            if not self.manners(f"{step} on {name}", step, reaction):
                continue
            state, data = await visit.memory()
            kept = step.text in json.dumps(data, default=str, ensure_ascii=False)
            kept = kept or (not self.logs_commands and visit.mentions(step.text) > mentioned)
            if kept or ((state, data) != memory and self.is_echoed(visit, step, reaction)):
                text = f"{step} on {name} is taken as the answer"
                self.report("FAIL", "eaten-command", text, *step.causes)
                continue
            if command in known:
                leaves = leaves or state is None or self.is_entrance(visit.screen)
            if command == "cancel" and command in known:
                self.still_there(f"{step} on {name}", step, memory, (state, data))
            elif command == "help" and (state != memory[0] or lost_answers(memory[1], data)):
                text = f"/help on {name} drops the answers"
                self.report("LOOK", "help-loses-form", text, *step.causes)
        if not leaves:
            text = f"no button or command leaves {name}"
            self.report("FAIL", "trapped", text, "trapped")
        sticker = Step("sticker")
        if (visit := await self.visit(node.trail)) and (reaction := await visit.do(sticker)):
            self.manners(f"a sticker on {name}", sticker, reaction)

    def is_echoed(self, visit: Visit, step: Step, reaction: Reaction) -> bool:
        """Whether the bot repeats a command or passes it on, as it does with an answer."""
        usual = [node.screen.text for node in self.nodes if node.trail == (step,)]
        told = [visit.screen.text, *(body_of(message) for _, message in reaction.elsewhere)]
        return any(step.text in text for text in told) and not any(step.text in t for t in usual)

    def is_entrance(self, screen: Screen) -> bool:
        """Whether a command opens this very question, so that the form begins again."""
        entrances = [node.screen for node in self.nodes if len(node.trail) == 1]
        return any(entry.state == screen.state and entry.shows(screen) for entry in entrances)

    # Judging the map

    def read_map(self) -> None:
        final: list[str] = []
        for node in self.nodes:
            refused = [door for door in node.doors if door.refused]
            if refused and not any(self.leads_on(node, door) for door in node.doors):
                tried = ", ".join(str(door.step) for door in refused)
                text = f"{self.name(node.screen)} refuses {tried}; pass --type with a valid answer"
                self.report("NOTE", "needs-input", text)
            for door in node.doors:
                target = self.nodes[door.to - 1] if door.to else node
                if target is node:
                    continue
                if door.offered and door.closed:
                    self.one_way(node, door, target)
                asked = node.screen.state
                forward = asked and target.screen.state not in (None, asked)
                if forward and not self.reaches(target, lambda n: n.screen.state == asked, True):  # noqa: B023
                    final.append(f"“{node.screen.title}”")
        if final:
            questions = ", ".join(dict.fromkeys(final))
            text = f"no way to correct {questions} later without starting over"
            self.report("LOOK", "no-correction", text)

    def leads_on(self, node: Node, door: Door) -> bool:
        """Whether the form accepts this step as progress, not as a way out."""
        if door.offered:
            leads = bool(door.to) or door.beyond
            return leads and not (BACK.search(door.step.text) or CANCEL.search(door.step.text))
        return not door.refused

    def one_way(self, node: Node, door: Door, target: Node) -> None:
        """The button replaced the screen, and nothing on the new one leads back."""
        here, there = node.screen, target.screen
        if target.home or not target.explored or there.back or here.place == there.place:
            return
        if BACK.search(door.step.text):
            return
        ways = [way for way in target.doors if way.offered and way.to]
        exits = ", ".join(dict.fromkeys(str(way.step) for way in ways[:3]))
        if there.state and here.state:
            passed = [n.screen.state for n in self.nodes if n.trail == node.trail[: len(n.trail)]]
            kept = any(way.screen.state or way.screen.answers for way in ways)
            if there.state not in passed[:-1] or kept:
                return  # moving forward is judged by ``no-correction``
            detail = f"without a new answer the only way out is {exits}, which drops the others"
        elif here.state or there.state or (not ways and (door.saved or door.note)):
            return  # the form begins or is over, or the screen is a final receipt
        elif self.reaches(target, lambda n: n is node or n.home or n.screen.shows(here)):
            return
        else:
            nothing = "none of its buttons works" if there.buttons else "it has no button"
            detail = f"it offers only {exits}, and none leads back" if exits else nothing
        text = f"{door.step} on {self.name(here)} opens {self.name(there)}: {detail}"
        self.report("LOOK", "one-way", text, repr((here.kind, exits)))

    def reaches(self, start: Node, wanted: Callable[[Node], bool], form: bool = False) -> bool:
        """Whether the screens offer a way (inside one form also by answers) to a wanted one."""
        seen, queue = {start.number}, [start]
        while queue:
            node = queue.pop()
            if wanted(node) or not node.explored:  # beyond the walk nothing is certain
                return True
            for door in node.doors:
                target = self.nodes[door.to - 1] if door.to else node
                inside = target.screen.state is not None if form else door.offered
                if inside and target.number not in seen:
                    seen.add(target.number)
                    queue.append(target)
        return False


def known_commands(router: Router) -> list[str]:
    """Commands with a handler, in registration order."""
    names: list[str] = []
    for handler in router.message.handlers:
        for item in handler.filters or ():
            command = getattr(item.callback, "__self__", item.callback)
            if isinstance(command, Command):
                names += [name for name in command.commands if isinstance(name, str)]
    for child in router.sub_routers:
        names += known_commands(child)
    return names


# --- Output --------------------------------------------------------------------------------


def draw(node: Node) -> str:
    lines = [line for line in node.screen.text.splitlines() if line.strip()] or ["(no text)"]
    text = lines[:4] + ([f"… {len(lines) - 4} more lines"] if len(lines) > 4 else [])
    if chat := next((step.text for step in node.trail if step.kind == "as"), None):
        text[0] = f"in chat {chat}: {text[0]}"
    if node.after:
        text[0] += f"   (after {node.after}: {' '.join(map(str, node.trail[-2:]))})"
    elif len(node.trail) == 1:
        text[0] = f"{node.trail[0]}: {text[0]}"
    out = [f"{node.number:>3}  {text[0][:110]}", *(f"     {line[:110]}" for line in text[1:])]
    doors = {door.step: door for door in node.doors if not door.refused}

    def show(step: Step) -> str:
        door = doors.pop(step, None)
        if door is None:
            return str(step)
        target = f" → {'like ' if door.alike else ''}{door.to}"
        target = target if door.to and door.to != node.number and "changes" not in door.note else ""
        return f"{step}{target}{f' ({door.note})' if door.note else ''}"

    seen: Counter[str] = Counter()
    for row in node.screen.rows:
        cells = []
        for button in row:
            cells.append(show(Step("press", button.text, seen[button.text])))
            seen[button.text] += 1
        out.append("       " + "  ".join(cells))
    for row in node.screen.keyboard:
        out.append("     ⌨ " + "  ".join(show(Step("key", button.text)) for button in row))
    typed: dict[str, list[str]] = defaultdict(list)
    for step in list(doors):
        typed[show(step).removeprefix(str(step))].append(str(step))
    for door in node.doors:
        if door.refused:
            typed[f": not accepted, {door.note}"].append(str(door.step))
    guesses = {str(Step("say", text)) for text in GUESSES}
    for outcome, steps in typed.items():
        if guesses <= set(steps):
            steps = ["any text", *(step for step in steps if step not in guesses)]
        out.append(f"       {', '.join(steps)}{outcome}")
    return "\n".join(out)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        prog="walk-bot.py",
        description=(
            "Walk an aiogram 3 bot offline like an impatient person and print a map of its "
            "screens. FAIL lines are wrong for any bot, LOOK lines need a decision."
        ),
        epilog=(
            "examples, from the project's folder with its Python:\n"
            "  python walk-bot.py app.main:make_dispatcher\n"
            "  python walk-bot.py 'app.main:make_dispatcher(Settings(admin=1))' --user 1\n"
            "  python walk-bot.py bot:router --group --type 'Baker Street 221B'\n"
            "\n"
            "TARGET is a Dispatcher, a Router, a (Bot, Dispatcher) pair or a function that\n"
            "returns one, called with test values if it needs any. In the map, a button without\n"
            "an arrow was not pressed: it looks like its neighbours or is too far from the start.\n"
            "Exit codes: 0 no FAIL, 1 FAIL found, 2 cannot walk, 3 aiogram is not installed for\n"
            "this Python."
        ),
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    add = parser.add_argument
    add("target", metavar="TARGET", help="module:name, imported from the current folder")
    add("--type", action="append", metavar="TEXT", help="a message to try, in forms and outside")
    add("--open", action="append", metavar="TEXT", help="open this too, e.g. '/start item_5'")
    add("--file", type=Path, metavar="PATH", help="the document to send to the bot")
    add("--group", action="store_true", help="walk in a group where another member presses too")
    add("--user", type=int, metavar="ID", help="walk as this user, for example an admin")
    add("--language", metavar="CODE", help="language of the person's Telegram, for example uk")
    add("--depth", type=int, default=12, help="steps from the start (default 12)")
    add("--screens", type=int, default=60, help="screens to open (default 60)")
    add("--seconds", type=int, default=50, help="time limit (default 50)")
    add("--json", action="store_true", help="machine-readable output")
    return parser.parse_args()


async def explore(options: argparse.Namespace, folder: Path) -> Walk:
    go_offline()
    asyncio.get_running_loop().set_task_factory(follow)
    walk = Walk(Project(options.target, Disk(folder)), options)
    watch = (walk, threading.get_ident())
    threading.Thread(target=watch_for_hanging, args=watch, daemon=True).start()
    await walk.run()
    return walk


def main() -> int:
    options = parse_args()
    if options.file and not options.file.is_file():
        print(f"no such file: {options.file}", file=sys.stderr)
        return EXIT_USAGE
    options.file = options.file and options.file.resolve()
    home = Path.cwd()
    with tempfile.TemporaryDirectory(prefix="walk-bot-", ignore_cleanup_errors=True) as folder:
        try:
            with contextlib.redirect_stdout(io.StringIO()):
                walk = asyncio.run(explore(options, Path(folder).resolve()))
        except CannotWalk as exc:
            print(exc, file=sys.stderr)
            return EXIT_USAGE
        except Exception as exc:
            reason = " at ".join(filter(None, describe(exc)))
            print(f"the bot did not start: {reason}", file=sys.stderr)
            return EXIT_USAGE
        finally:
            os.chdir(home)
    levels = ("FAIL", "LOOK", "NOTE")
    findings = list(dict.fromkeys(walk.findings.values()))
    findings.sort(key=lambda finding: levels.index(finding.level))
    failed = any(finding.level == "FAIL" for finding in findings)
    if options.json:
        screens = [
            {
                "number": node.number,
                "text": node.screen.text,
                "buttons": labels(node.screen.rows),
                "keyboard": labels(node.screen.keyboard),
                "state": node.screen.state,
                "doors": [{"step": str(d.step), "to": d.to, "note": d.note} for d in node.doors],
            }
            for node in walk.nodes
        ]
        report = {"screens": screens, "findings": [vars(f) for f in findings], "cut": walk.cut}
        print(json.dumps(report, ensure_ascii=False, indent=2))
    else:
        print("\n".join(draw(node) for node in walk.nodes))
        cut = f", {walk.cut}" if walk.cut else ""
        print(f"\n{len(walk.nodes)} screens, {walk.steps} steps{cut}\n")
        nothing = "Nothing to fix on the paths walked." if walk.nodes else "The bot showed nothing."
        print("\n".join(map(str, findings)) or nothing)
    return EXIT_FINDINGS if failed else EXIT_OK


if __name__ == "__main__":
    code = main()
    sys.stdout.flush()
    sys.stderr.flush()
    os._exit(code)  # threads that the bot left running must not keep the walk open
