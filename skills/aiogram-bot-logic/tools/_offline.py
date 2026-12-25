"""An offline Telegram and a disposable copy of the project, used by ``walk-bot.py``.

The project's own code runs, so the walk keeps it harmless: connections and other programs
are refused, the code works in a temporary copy of its folder, and SQLite files are opened
as copies wherever they are. This guards against accidents, not against hostile code: a C
library that opens connections by itself, such as grpc, is not covered, though known database
drivers are. The fake Telegram applies sends and edits and refuses what the Bot API documents
as an error, such as an edit that changes nothing or a name that breaks the markup.
"""

from __future__ import annotations

import asyncio
import contextlib
import contextvars
import enum
import functools
import html
import importlib
import inspect
import itertools
import json
import logging
import multiprocessing.process
import os
import random
import re
import shutil
import sqlite3
import sqlite3.dbapi2
import sys
import sysconfig
import tempfile
import time
import typing
import urllib.parse
from collections import defaultdict, deque
from collections.abc import Callable, Container, Iterator
from dataclasses import dataclass, field
from datetime import date, datetime
from pathlib import Path
from typing import Any

from aiogram import Bot, Dispatcher, Router
from aiogram.client.default import DefaultBotProperties
from aiogram.client.session.base import BaseSession
from aiogram.exceptions import TelegramBadRequest, TelegramNetworkError
from aiogram.methods.base import Response
from aiogram.types import Message

FAKE_TOKEN = "123456:TEST"
BOT_USER = {"id": 123456, "is_bot": True, "first_name": "Bot", "username": "walk_bot"}
MOST_FILES, LARGE_FILE = 20_000, 2_000_000  # a bigger folder is probably the wrong one
NOT_COPIED = shutil.ignore_patterns(
    *(".git", ".hg", ".venv", "venv", "env", "node_modules", "__pycache__", "*.pyc", ".*_cache")
)
WRITING = os.O_WRONLY | os.O_RDWR | os.O_APPEND | os.O_CREAT | os.O_TRUNC
CHANGES_FILES = {
    *("os.chmod", "os.link", "os.mkdir", "os.remove", "os.rename", "os.rmdir", "os.symlink"),
    *("os.truncate", "shutil.rmtree"),
}
IN_MEMORY = "memory "  # how the names of SQLite databases without a file begin
TEXT_DATA = (".json", ".jsonl", ".csv", ".tsv", ".txt", ".yaml", ".yml")
CONNECTS = {"socket.connect", "socket.getaddrinfo", "socket.gethostbyname", "socket.sendto"}
STARTS_PROGRAMS = {"subprocess.Popen", "os.system", "os.exec", "os.posix_spawn", "os.spawn"}
C_DRIVERS = ("psycopg", "psycopg2", "MySQLdb", "pyodbc", "oracledb")
INSTALLED = re.compile(rf"^{re.escape(sysconfig.get_path('stdlib'))}|(site|dist)-packages")
TAP = "walk-tap-"  # begins the ID of every press, so that a note of it is not taken for an order
NUMBER = re.compile(r"(?:(.*)\.)?(-?\d{1,6})")


class Kept(typing.NamedTuple):
    """One table, file or list: how long it is, its numbers and a fingerprint of all of it."""

    size: int = 0
    numbers: tuple[tuple[str, int], ...] = ()  # a price, a stock or a counter with its place
    mark: int = 0


Stored = dict[str, Kept]


class Pace:
    """Keeps two presses in step: a request or a pause lasts until the other got as far.

    A real request takes a while, and the other press is handled in the meantime.
    """

    def __init__(self) -> None:
        self.waiting: asyncio.Event | None = None
        self.alone = False

    async def step(self) -> None:
        if self.waiting or self.alone:
            self.release()
            return
        here = self.waiting = asyncio.Event()
        with contextlib.suppress(TimeoutError):  # the other may wait for a lock held here
            await asyncio.wait_for(here.wait(), 0.05)
        if self.waiting is here:
            self.waiting = None

    def release(self) -> None:
        if self.waiting:
            self.waiting.set()
        self.waiting = None

    def leave(self) -> None:
        self.alone = True
        self.release()


@dataclass
class Clock:
    """How long a handler keeps the person waiting. Its pauses are skipped, but counted."""

    pace: Pace | None = None
    begun: float = field(default_factory=time.monotonic)
    skipped: list[float] = field(default_factory=list)
    tasks: list[asyncio.Task[Any]] = field(default_factory=list)  # that the handler has started

    @property
    def elapsed(self) -> float:
        return time.monotonic() - self.begun + sum(self.skipped)


clock: contextvars.ContextVar[Clock | None] = contextvars.ContextVar("clock", default=None)
real_sleep, blocking_sleep = asyncio.sleep, time.sleep
chance = random.Random()


class CannotWalk(Exception):
    """The project could not be loaded, or it needs something the walk does not have."""


class Refused(PermissionError):
    """The walk does not allow this, which says nothing about the bot."""


def refuse_connection(*args: Any, **kwargs: Any) -> typing.NoReturn:
    raise ConnectionRefusedError("the walk is offline; build the bot with a local fake")


def refuse_program(*args: Any, **kwargs: Any) -> typing.NoReturn:
    raise Refused("the walk does not start other programs")


def skip(delay: float) -> bool:
    """Count a handler's pause instead of taking it, unless it repeats like a schedule."""
    watch = clock.get()
    if watch is None or len(watch.skipped) > 100:
        return False
    watch.skipped.append(max(0.0, delay))
    return True


def follow(loop: asyncio.AbstractEventLoop, work: Any, **options: Any) -> asyncio.Task[Any]:
    """Create a task that belongs to the press, but whose pauses hold up nobody else."""
    if watch := clock.get():
        own = Clock(watch.pace, watch.begun, [*watch.skipped], watch.tasks)
        options["context"] = options.get("context") or contextvars.copy_context()
        options["context"].run(clock.set, own)
    task: asyncio.Task[Any] = asyncio.Task(work, loop=loop, **options)
    if watch:
        watch.tasks.append(task)
    return task


async def keep_pace() -> None:
    if (watch := clock.get()) and watch.pace:
        await watch.pace.step()


async def quick_sleep(delay: float, result: Any = None) -> Any:
    await keep_pace()
    return await real_sleep(0 if skip(delay) else delay, result)


def quick_blocking_sleep(delay: Any) -> None:
    if not skip(delay):
        blocking_sleep(delay)


def repeat_chance() -> None:
    """Draw the same random numbers on every visit, so that a new order code is no news."""
    chance.seed(0)
    random.seed(0)


def go_offline() -> None:
    """Replace what ``Disk.watch`` cannot see, and make waiting instant."""
    for name in C_DRIVERS:
        with contextlib.suppress(ImportError):
            driver = importlib.import_module(name)
            kinds = [getattr(driver, kind, None) for kind in ("Connection", "AsyncConnection")]
            for owner in filter(None, (driver, *kinds)):
                setattr(owner, "connect", refuse_connection)  # noqa: B010
    if on_windows := getattr(asyncio, "IocpProactor", None):
        on_windows.connect = refuse_connection
    multiprocessing.process.BaseProcess.start = refuse_program  # type: ignore[method-assign]
    asyncio.sleep, time.sleep = quick_sleep, quick_blocking_sleep
    for owner, name in ((os, "urandom"), (random, "_urandom")):  # for ``secrets`` and ``uuid``
        setattr(owner, name, chance.randbytes)
    sys.stdin = open(os.devnull)  # noqa: SIM115 - nobody is there to type a token
    tokens = [name for name in os.environ if name.upper().endswith("TOKEN")]
    os.environ.update(dict.fromkeys(["BOT_TOKEN", "TELEGRAM_BOT_TOKEN", *tokens], FAKE_TOKEN))
    logging.disable(logging.CRITICAL)


class Connection(sqlite3.Connection):
    """Tells, even after its end, how many of its changes nobody has committed."""

    settled = 0
    left: int | None = None

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        self.set_trace_callback(None)

    def set_trace_callback(self, trace: Callable[[str], object] | None) -> None:
        """See every statement, also the ones that begin a transaction without being asked."""

        def notice(statement: str) -> None:
            self.settle()
            if trace:
                trace(statement)

        super().set_trace_callback(notice)

    def settle(self) -> None:
        if not self.in_transaction:  # so what has changed until now is safe
            self.settled = self.total_changes

    def waiting(self) -> int:
        if self.left is not None:
            return self.left
        self.settle()
        return self.total_changes - self.settled

    def close(self) -> None:
        with contextlib.suppress(sqlite3.Error):  # closed twice
            self.left = self.waiting()
        super().close()


def is_open(connection: sqlite3.Connection) -> bool:
    try:
        return connection.total_changes >= 0
    except sqlite3.Error:
        return False


class Disk:
    """Give the project a copy of its folder and tell what it has stored there."""

    def __init__(self, folder: Path) -> None:
        self.source, self.root = Path.cwd(), folder / "project"
        self.folder, self.files = folder, 0
        self.numbers = itertools.count()
        self.connect = sqlite3.connect
        self.databases: dict[str, Path] = {}
        self.connections: list[tuple[str, sqlite3.Connection]] = []
        self.counted: dict[Path, tuple[Any, Stored]] = {}
        self.written: set[str] = set()
        shutil.copytree(self.source, self.root, ignore=NOT_COPIED, copy_function=self.copy)
        self.temporary = folder / "temporary"
        self.temporary.mkdir()
        tempfile.tempdir = str(self.temporary)
        os.environ.update(dict.fromkeys(["TMPDIR", "TEMP", "TMP"], tempfile.tempdir))
        os.chdir(self.root)
        sys.path[:0] = [str(self.root), str(self.root / "src")]
        sys.pycache_prefix, sys.dont_write_bytecode = str(folder / "pycache"), False
        sqlite3.connect = sqlite3.dbapi2.connect = self.open_database  # type: ignore[assignment]
        sys.addaudithook(self.watch)

    def copy(self, source: str, target: str) -> None:
        self.files += 1
        if self.files > MOST_FILES:
            raise CannotWalk(f"{self.source} has too many files; run this from the bot's folder")
        if Path(source).name.startswith(".env") or os.path.getsize(source) > LARGE_FILE:
            with contextlib.suppress(OSError):  # secrets and big files stay in one place
                os.symlink(source, target)
                return
        shutil.copy2(source, target)

    def watch(self, event: str, args: tuple[Any, ...]) -> None:
        """Refuse connections, programs and changes outside the copy. Note the files written."""
        if event in CONNECTS:
            refuse_connection()
        if event in STARTS_PROGRAMS:
            refuse_program()
        if event in ("os.remove", "os.rmdir") and args[1] != -1:
            return  # the name is relative to a folder that ``shutil.rmtree`` has named before
        if event == "open":
            names = args[:1] if isinstance(args[2], int) and args[2] & WRITING else ()
        else:
            names = args if event in CHANGES_FILES else ()
            names = args[1:2] if event in ("os.link", "os.symlink") else names
        for name in names:
            if isinstance(name, (str, bytes, os.PathLike)):
                path = os.path.realpath(os.fsdecode(name))  # a link leads to the real file
                original = path.startswith(f"{self.source}{os.sep}")
                if original or not path.startswith((str(self.folder), os.devnull)):
                    raise Refused(f"the walk does not change {path}; pass a test path")
                self.written.add(path)

    def reset(self) -> None:
        """Put the folder back, so that every visit starts with the same data."""
        self.restart()
        self.drop(list(self.databases))
        self.files = 0
        shutil.rmtree(self.temporary, ignore_errors=True)
        self.temporary.mkdir(exist_ok=True)
        for path in map(Path, sorted(self.written)):  # a folder comes before what is in it
            if path.is_relative_to(self.root) and path != self.root:
                self.restore(path, self.source / path.relative_to(self.root))
        self.written.clear()

    def restart(self) -> None:
        """Connections and what was only in memory are gone with the process."""
        for _, connection in self.connections:
            with contextlib.suppress(sqlite3.Error):
                connection.close()
        self.connections = []
        self.drop([key for key in self.databases if key.startswith(IN_MEMORY)])

    def drop(self, databases: list[str]) -> None:
        for key in databases:
            copy = self.databases.pop(key)
            self.counted.pop(copy, None)
            for tail in ("", "-wal", "-shm", "-journal"):
                with contextlib.suppress(OSError):
                    os.unlink(f"{copy}{tail}")

    def restore(self, path: Path, original: Path) -> None:
        if path.is_dir() and not path.is_symlink():
            if not original.is_dir():
                shutil.rmtree(path, ignore_errors=True)
            return
        path.unlink(missing_ok=True)
        if original.is_dir():
            shutil.copytree(original, path, ignore=NOT_COPIED, copy_function=self.copy)
        elif original.is_file() and path.parent.is_dir():
            self.copy(str(original), str(path))

    def open_database(self, database: Any, *args: Any, **kwargs: Any) -> sqlite3.Connection:
        """Stand in for ``sqlite3.connect``: every visit works on its own copy of the file."""
        name, query = os.fsdecode(database), ""
        if kwargs.get("uri") and name.startswith("file:"):
            parts = urllib.parse.urlsplit(name)
            name, query = urllib.parse.unquote(parts.path), parts.query
        memory = name in ("", ":memory:") or "mode=memory" in query
        private = memory and not (name and "cache=shared" in query)
        key = f"{IN_MEMORY}{next(self.numbers) if private else name}"
        key = key if memory else os.path.realpath(name)
        if memory and not any(is_open(c) for used, c in self.connections if used == key):
            self.drop([used for used in self.databases if used == key])  # gone with its last user
        if key not in self.databases:
            copy = self.folder / f"{next(self.numbers)}.sqlite3"
            if not memory and os.path.isfile(key) and os.path.getsize(key) > 20 * LARGE_FILE:
                raise CannotWalk(f"{key} is too big to copy for every visit; pass a test database")
            for tail in ("", "-wal", "-shm"):
                if not memory and os.path.isfile(key + tail):
                    shutil.copy(key + tail, f"{copy}{tail}")
            self.databases[key] = copy
        target = str(self.databases[key])
        if query and not memory:
            target = f"{self.databases[key].as_uri()}?{query}"
        own = kwargs.get("factory", sqlite3.Connection)
        if len(args) < 5 and isinstance(own, type):  # the project may bring a class of its own
            kwargs["factory"] = type("Connection", (Connection, own), {})
        connection: sqlite3.Connection = self.connect(target, *args, **kwargs)
        self.connections.append((key, connection))
        return connection

    def waiting(self) -> list[int]:
        """How many changes of each connection wait for a commit or were dropped without one."""
        return [c.waiting() if isinstance(c, Connection) else 0 for _, c in self.connections]

    def stored(self) -> Stored:
        """How much the bot keeps in SQLite tables and in text files such as JSON or CSV."""
        found: Stored = {}
        for copy in self.databases.values():
            files = [Path(f"{copy}{tail}") for tail in ("", "-wal")]
            stamp = [(s.st_mtime_ns, s.st_size) for f in files if f.exists() and (s := f.stat())]
            if self.counted.get(copy, (None,))[0] != stamp:
                self.counted[copy] = (stamp, self.tables(copy))
            found.update(self.counted[copy][1])
        for name in self.written:
            if name.endswith(TEXT_DATA) and os.path.isfile(name):
                with contextlib.suppress(ValueError, OSError):
                    text = Path(name).read_text("utf-8")
                    values = text.splitlines()
                    if name.endswith(".json"):
                        values = list(leaves(json.loads(text), (), set()))
                    found[os.path.basename(name)] = measure(values)
        return found

    def mentions(self, text: str) -> int:
        """How many times this text is kept in databases and files."""
        copies = [f"{copy}{tail}" for copy in self.databases.values() for tail in ("", "-wal")]
        files = [name for name in self.written if name.endswith(TEXT_DATA)]
        kept = [Path(name).read_bytes() for name in {*copies, *files} if os.path.isfile(name)]
        return sum(content.count(text.encode()) for content in kept)

    def tables(self, copy: Path) -> Stored:
        found: Stored = {}
        with contextlib.suppress(sqlite3.Error):
            db = self.connect(f"{copy.as_uri()}?mode=ro", uri=True, timeout=0)
            with contextlib.closing(db):
                names = db.execute("select name from sqlite_master where type = 'table'")
                for (name,) in names.fetchall():
                    if name.startswith("sqlite_"):  # its own counters
                        continue
                    (count,) = db.execute(f'select count(*) from "{name}"').fetchone()
                    found_rows = db.execute(f'select * from "{name}" limit 2000')
                    columns = [column[0] for column in found_rows.description]
                    rows = found_rows.fetchall()
                    cells = [cell for row in rows for cell in zip(columns, row, strict=True)]
                    numbers = [c for c in cells if isinstance(c[1], int) and abs(c[1]) < 10**6]
                    found[name] = Kept(count, tuple(sorted(numbers)), hash(repr(rows)))
        return found


def measure(values: list[str]) -> Kept:
    numbers = [
        (re.sub(r"\d+", "#", found[1] or ""), int(found[2]))
        for found in map(NUMBER.fullmatch, values)
        if found
    ]
    return Kept(len(values), tuple(sorted(numbers)), hash(tuple(values)))


def leaves(value: Any, own: Container[str], seen: set[int]) -> Iterator[str]:
    """Flatten data, so that a longer list or a new key counts as more of it.

    Objects are opened if their class comes from one of the project's ``own`` modules. Times
    are only counted: a bot that remembers when it was last used has not saved anything. The
    same goes for a bot that remembers which presses it has seen.
    """
    if isinstance(value, str) and value.startswith(TAP):
        return
    if isinstance(value, (float, datetime)):
        yield ""
    elif isinstance(value, (str, int, bytes, date, enum.Enum, type(None))):
        yield repr(value)
    elif id(value) not in seen:
        seen.add(id(value))
        if type(value).__module__ in own and not isinstance(value, (type, Router)):
            value = getattr(value, "__dict__", {})
        if isinstance(value, dict):
            for key, item in list(value.items()):
                if str(key).startswith(TAP) and isinstance(item, (bool, float, datetime)):
                    continue
                yield from (f"{key}.{leaf}" for leaf in leaves(item, own, seen))
        elif isinstance(value, (list, tuple, set, frozenset, deque)):
            for item in list(value):
                yield from leaves(item, own, seen)


class Project:
    """The bot under test, imported again for every visit so that nothing leaks between them."""

    def __init__(self, target: str, disk: Disk) -> None:
        self.module, _, self.attribute = target.partition(":")
        self.target, self.disk = target, disk
        self.others = set(sys.modules)
        self.endless: set[str] = set()  # names of background work that never ended
        if not self.attribute:
            raise CannotWalk("name the dispatcher as module:name, such as app.main:make_dispatcher")

    def modules(self) -> dict[str, Any]:
        """What was imported for the bot and is not an installed package."""
        found = {}
        for name in set(sys.modules) - self.others:
            module = sys.modules[name]
            places = [getattr(module, "__file__", None), *getattr(module, "__path__", ())]
            if any(place and not INSTALLED.search(str(place)) for place in places):
                found[name] = module
        return found

    def held(self, dispatcher: Dispatcher) -> dict[str, list[str]]:
        """What the bot keeps in memory: in its modules, its handlers or its dispatcher."""
        modules = self.modules()
        named = [item for module in modules.values() for item in vars(module).items()]
        named += dispatcher.workflow_data.items()
        for router in dispatcher.chain_tail:
            for handler in (*router.message.handlers, *router.callback_query.handlers):
                function = inspect.unwrap(handler.callback)
                names = getattr(getattr(function, "__code__", None), "co_freevars", ())
                cells = getattr(function, "__closure__", None) or ()
                for name, cell in zip(names, cells, strict=False):
                    with contextlib.suppress(ValueError):  # a variable that is not set yet
                        named.append((name, cell.cell_contents))
        found: dict[str, list[str]] = {}
        seen: set[int] = set()
        for name, value in named:
            holds = isinstance(value, (dict, list, set, deque)) or type(value).__module__ in modules
            if holds and not name.startswith("__") and id(value) not in seen:
                seen.add(id(value))
                found[name] = list(itertools.islice(leaves(value, modules, set()), 500))
        return found

    def load(self) -> Any:
        for name in self.modules():
            del sys.modules[name]
        try:
            return eval(self.attribute, vars(importlib.import_module(self.module)))
        except (ImportError, AttributeError, NameError, SyntaxError) as exc:
            raise CannotWalk(f"cannot load {self.target}: {exc}") from exc

    async def build(self, telegram: Telegram) -> tuple[Bot, Dispatcher]:
        found = self.load()
        if callable(found) and not isinstance(found, Router):
            missing = [
                name
                for name, parameter in inspect.signature(found).parameters.items()
                if parameter.default is parameter.empty
                and parameter.kind not in (parameter.VAR_POSITIONAL, parameter.VAR_KEYWORD)
            ]
            if missing:
                values = ", ".join(f"{name}=..." for name in missing)
                raise CannotWalk(
                    f"{self.target} needs {', '.join(missing)}. Call it with test values, as in "
                    f"'{self.target}({values})'; names from {self.module} can be used there"
                )
            found = found()
        if inspect.isawaitable(found):
            found = await found
        parts = found if isinstance(found, tuple) else (found,)
        bot = next((part for part in parts if isinstance(part, Bot)), None)
        router = next((part for part in parts if isinstance(part, Router)), None)
        if router is None:
            raise CannotWalk(f"{self.target} gave {type(found).__name__}, not a Dispatcher")
        if not isinstance(router, Dispatcher):
            dispatcher = Dispatcher()
            dispatcher.include_router(router)
            router = dispatcher
        bot = bot or Bot(FAKE_TOKEN, telegram, default=self.defaults)
        bot.session = telegram
        return bot, router

    @functools.cached_property
    def defaults(self) -> DefaultBotProperties:
        """Read the parse mode from the project's sources when TARGET gives no Bot."""
        pattern = r"DefaultBotProperties\([^)]*?parse_mode\s*=\s*[\w.]*[.\"'](\w+)"
        for path in self.disk.root.rglob("*.py"):
            if found := re.search(pattern, path.read_text("utf-8", errors="ignore")):
                mode = {"HTML": "HTML", "MARKDOWN_V2": "MarkdownV2"}.get(found[1], found[1])
                return DefaultBotProperties(parse_mode=mode)
        return DefaultBotProperties()


# --- Telegram ------------------------------------------------------------------------------

FILE = {"file_id": "walk", "file_unique_id": "walk"}
FRAME = {**FILE, "width": 1, "height": 1}
MEDIA: dict[str, Any] = {
    "photo": [FRAME],
    "document": FILE,
    "audio": {**FILE, "duration": 1},
    "voice": {**FILE, "duration": 1},
    "video": {**FRAME, "duration": 1},
    "animation": {**FRAME, "duration": 1},
    "video_note": {**FILE, "length": 1, "duration": 1},
    "sticker": {**FRAME, "type": "regular", "is_animated": False, "is_video": False},
}
KNOWN_ANSWERS: dict[str, dict[str, Any]] = {
    "getMe": BOT_USER,
    "getFile": {"file_path": "documents/walk"},
}
NOT_AN_ACTION = {"text", "style", "icon_custom_emoji_id"}
HTML_TAG = re.compile(r"<(/?)([a-zA-Z][\w-]*)[^<>]*>|<")
HTML_TAGS = {
    *("a", "b", "blockquote", "code", "del", "em", "i", "ins", "pre", "s", "span", "strike"),
    *("strong", "u"),
}
CODE = r"```(?:\w*\n)?(?P<pre>.*?)```|`(?P<code>(?:\\.|[^`\\])*)`"
MARKDOWN = re.compile(  # nothing is nested here, and an unpaired mark is an error
    rf"\\(?P<plain>[_*`\[])|{CODE}|\[(?P<label>[^\]]*)\]\([^)]*\)"
    r"|\*(?P<bold>[^*]*)\*|_(?P<italic>[^_]*)_|(?P<open>[*_`])",
    re.DOTALL,
)
MARKDOWN_V2 = re.compile(
    rf"\\(?P<plain>.)|{CODE}|!?\[(?P<label>(?:\\.|[^\]\\])*)\]\((?:\\.|[^)\\])*\)"
    r"|^(?:\*\*)?(?P<quote>>)|(?P<mark>\|\||__|[*_~])|(?P<reserved>[\[\]()`>#+=|{}.!-])",
    re.DOTALL | re.MULTILINE,
)
FORMAT = "walk_format"  # the markup of a message, because the same words may look different

Reject = Callable[[str], typing.NoReturn]


class Telegram(BaseSession):
    """Keep chats in Bot API form. ``log`` records everything the bot did, in order."""

    def __init__(self, upload: Path | None = None) -> None:
        super().__init__()
        self.upload = upload
        self.chats: dict[Any, dict[int, dict[str, Any]]] = defaultdict(dict)
        self.about: dict[Any, dict[str, Any]] = {}
        self.keyboards: dict[Any, list[list[dict[str, Any]]]] = {}
        self.log: list[tuple[Any, ...]] = []
        self.commands: list[str] = []
        self.lose_reply: Callable[[Any], bool] = lambda chat: False
        self.ids = itertools.count(10_001)  # no price or stock looks like one of these

    async def close(self) -> None:
        pass

    async def stream_content(self, *args: Any, **kwargs: Any) -> Any:
        yield self.upload.read_bytes() if self.upload else b"walk"

    async def make_request(self, bot: Bot, method: Any, timeout: int | None = None) -> Any:
        await keep_pace()
        files: dict[str, Any] = {}
        body = {
            key: self.prepare_value(value, bot=bot, files=files, _dumps_json=False)
            for key, value in method.model_dump(warnings=False).items()
        }
        body = {key: value for key, value in body.items() if value}
        for key, file in files.items():
            body.setdefault("file_name", getattr(file, "filename", None) or key)
            size = sum([len(chunk) async for chunk in file.read(bot)])
            if not 0 < size <= 50_000_000:
                reason = "Request Entity Too Large" if size else "file must be non-empty"
                raise TelegramBadRequest(method=method, message=f"Bad Request: {reason}")
        if self.lose_reply(body.get("chat_id")):
            raise TelegramNetworkError(method=method, message="the reply was lost")
        reply = Response[method.__returning__]
        answer = {"ok": True, "result": self.respond(method, body)}
        return reply.model_validate(answer, context={"bot": bot}).result

    def respond(self, method: Any, body: dict[str, Any]) -> Any:
        name: str = method.__api_method__
        chat = body.get("chat_id")

        def reject(reason: str) -> typing.NoReturn:
            raise TelegramBadRequest(method=method, message=f"Bad Request: {reason}")

        if name == "answerCallbackQuery":
            text = str(body.get("text", ""))
            if len(text) > 200:
                reject("MESSAGE_TOO_LONG")
            watch = clock.get()
            delay = watch.elapsed if watch else 0.0
            self.log.append(("answer", body["callback_query_id"], text, delay))
            return True
        if name.startswith("editMessage"):
            return self.edit(name, body, reject)
        if name in ("deleteMessage", "deleteMessages"):
            for message_id in body.get("message_ids", [body.get("message_id")]):
                if self.chats[chat].pop(message_id, None):
                    self.log.append(("delete", chat, message_id))
                elif name == "deleteMessage":
                    reject("message to delete not found")
            return True
        if name == "sendMediaGroup":
            return [self.post(chat, self.media(item, body, reject)) for item in body["media"]]
        if name in ("copyMessage", "forwardMessage"):
            source = self.chats[body["from_chat_id"]].get(body["message_id"], {"text": "copy"})
            content = {k: v for k, v in source.items() if k in (*MEDIA, "text", "caption", FORMAT)}
            sent = self.post(chat, {**content, **self.markup(body, reject)})
            return {"message_id": sent["message_id"]} if name == "copyMessage" else sent
        if name.startswith("send") and method.__returning__ is Message:
            return self.send(name, body, reject)
        if name == "setMyCommands":
            self.commands += [item["command"] for item in body["commands"]]
        if method.__returning__ is bool:
            return True
        answer = sample(method.__returning__)
        if isinstance(answer, dict):
            answer.update(KNOWN_ANSWERS.get(name, {}))
        return answer

    def send(self, name: str, body: dict[str, Any], reject: Reject) -> dict[str, Any]:
        kind = re.sub(r"(?<!^)(?=[A-Z])", "_", name[4:]).lower()
        if name == "sendMessage":
            content = written(body, "text", 4096, reject)
        elif kind in MEDIA:
            content = self.media({"type": kind, **body}, body, reject)
        else:
            content = {"text": f"<{kind.replace('_', ' ')}>"}
        return self.post(body["chat_id"], {**content, **self.markup(body, reject)})

    def media(self, item: dict[str, Any], body: dict[str, Any], reject: Reject) -> dict[str, Any]:
        kind = str(getattr(item["type"], "value", item["type"]))
        file: dict[str, Any] = {**(FRAME if kind == "photo" else MEDIA[kind])}
        file["file_id"] = str(item.get("media") or item.get(kind))
        if kind == "document" and "file_name" in body:
            file["file_name"] = body["file_name"]
        content: dict[str, Any] = {kind: [file] if kind == "photo" else file}
        if item.get("caption"):
            content |= written(item, "caption", 1024, reject)
        return content

    def markup(self, body: dict[str, Any], reject: Reject) -> dict[str, Any]:
        """Attach inline buttons to the message; a reply keyboard belongs to the chat."""
        markup = body.get("reply_markup") or {}
        for button in itertools.chain.from_iterable(markup.get("inline_keyboard", [])):
            data = button.get("callback_data")
            if data is not None and not 1 <= len(data.encode()) <= 64:
                reject(f"BUTTON_DATA_INVALID ({len(data.encode())} bytes on [{button['text']}])")
            if not set(button) - NOT_AN_ACTION:
                reject("Text buttons are unallowed in the inline keyboard")
        if "keyboard" in markup:
            self.keyboards[body["chat_id"]] = markup["keyboard"]
        elif markup.get("remove_keyboard"):
            self.keyboards.pop(body["chat_id"], None)
        return {"reply_markup": markup} if markup.get("inline_keyboard") else {}

    def edit(self, name: str, body: dict[str, Any], reject: Reject) -> Any:
        if "inline_message_id" in body:
            return True
        chat, message_id = body["chat_id"], body["message_id"]
        message = self.chats[chat].get(message_id)
        if message is None:
            reject("message to edit not found")
        if message["from"] != BOT_USER:
            reject("message can't be edited")
        if "keyboard" in (body.get("reply_markup") or {}):
            reject("inline keyboard expected")
        replaced = {"reply_markup"}
        if name != "editMessageReplyMarkup":
            replaced |= {"text", "caption", FORMAT}
        if name == "editMessageMedia":
            replaced |= {*MEDIA}
        new = {key: value for key, value in message.items() if key not in replaced}
        if name == "editMessageText":
            if "text" not in message:
                reject("there is no text in the message to edit")
            new.update(written(body, "text", 4096, reject))
        elif name == "editMessageCaption":
            if "text" in message:
                reject("there is no caption in the message to edit")
            new.update(written(body, "caption", 1024, reject))
        elif name == "editMessageMedia":
            new.update(self.media(body["media"], body, reject))
        new.update(self.markup(body, reject))
        if new == message and "attach://" not in repr(new):  # another upload is another file
            reject(
                "message is not modified: specified new message content and reply markup "
                "are exactly the same as a current content and reply markup of the message"
            )
        self.chats[chat][message_id] = new
        self.log.append(("show", chat, message_id))
        return new

    def post(self, chat: Any, content: dict[str, Any], sender: Any = BOT_USER) -> dict[str, Any]:
        number = chat if isinstance(chat, int) else -1
        about = {"id": number, "type": "private" if number > 0 else "supergroup", "title": "Chat"}
        message = {
            "message_id": next(self.ids),
            "date": int(time.time()),
            "chat": self.about.get(chat, about),
            "from": sender,
            **content,
        }
        self.chats[chat][message["message_id"]] = message
        if sender is BOT_USER:
            self.log.append(("show", chat, message["message_id"]))
        return message


def written(body: dict[str, Any], key: str, limit: int, reject: Reject) -> dict[str, Any]:
    """The text a person reads and its markup, or an error if Telegram could not parse it."""
    source, mode = str(body.get(key) or ""), str(body.get("parse_mode") or "").upper()
    readers = {"HTML": from_html, "MARKDOWN": from_markdown, "MARKDOWNV2": from_markdown_v2}
    text = readers[mode](source, reject) if mode in readers else source
    if key == "text" and not text.strip():
        reject("message text is empty")
    if len(text) > limit:
        reject("message is too long" if key == "text" else "message caption is too long")
    entities = body.get("entities" if key == "text" else "caption_entities")
    markup = repr(entities) if entities else source if source != text else ""
    return {key: text, **({FORMAT: markup} if markup else {})}


def from_html(source: str, reject: Reject) -> str:
    opened: list[str] = []
    for tag in HTML_TAG.finditer(source):
        closing, name = tag.group(1), (tag.group(2) or "").lower()
        if name not in HTML_TAGS and not name.startswith("tg-"):
            reject(f'can\'t parse entities: unsupported start tag "{name}"')
        if not closing:
            opened.append(name)
        elif not opened or opened.pop() != name:
            reject(f'can\'t parse entities: unexpected end tag "</{name}>"')
    if opened:
        reject(f"can't parse entities: can't find end tag for \"{opened[-1]}\"")
    return html.unescape(HTML_TAG.sub("", source))


def from_markdown(source: str, reject: Reject) -> str:
    def read(found: re.Match[str]) -> str:
        if found["open"]:
            reject(f"can't parse entities: can't find the end of the entity after {found[0]}")
        return next(value for value in found.groups() if value is not None)

    return MARKDOWN.sub(read, source)


def from_markdown_v2(source: str, reject: Reject) -> str:
    opened: list[str] = []

    def read(found: re.Match[str]) -> str:
        if found["reserved"]:
            reject(
                f"can't parse entities: character '{found[0]}' is reserved and must be escaped "
                "with the preceding '\\'"
            )
        if found["label"] is not None:
            return from_markdown_v2(found["label"], reject)
        if mark := found["mark"]:
            if opened[-1:] == [mark]:
                opened.pop()
            elif mark != "||" or "**>" not in source:  # there it ends an expandable quotation
                opened.append(mark)
            return ""
        if found["quote"]:
            return ""
        return next(value for value in found.group("plain", "pre", "code") if value is not None)

    text = MARKDOWN_V2.sub(read, source)
    if opened:
        reject(f"can't parse entities: can't find the end of the entity after {opened[-1]}")
    return text


def sample(kind: Any) -> Any:
    """The smallest answer that a Bot API type accepts, for calls that only look things up."""
    if hasattr(kind, "model_fields"):
        fields = kind.model_fields.items()
        return {name: sample(info.annotation) for name, info in fields if info.is_required()}
    options = typing.get_args(kind)
    if typing.get_origin(kind) is list:
        return []
    if typing.get_origin(kind) is typing.Literal:
        return getattr(options[0], "value", options[0])
    if options:
        return sample(options[0])
    if isinstance(kind, type) and issubclass(kind, enum.Enum):
        return next(iter(kind)).value
    return {bool: False, int: 1, float: 1.0, str: "walk", datetime: 1}.get(kind)
