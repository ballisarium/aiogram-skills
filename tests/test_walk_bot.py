"""The walk has to notice real mistakes and must not touch the project it walks."""

from __future__ import annotations

import json
import os
import re
import shutil
import sqlite3
import subprocess
import sys
from concurrent.futures import Future, ThreadPoolExecutor
from pathlib import Path
from typing import Any

import pytest
from broken_bots import MISTAKES

TESTS = Path(__file__).parent
SKILL = TESTS.parent / "skills" / "aiogram-bot-logic"

CAREFUL = """
import os
import socket
import sqlite3
import subprocess
import sys
from pathlib import Path

from aiogram import Router
from aiogram.filters import Command
from aiogram.types import Message

ORIGINAL = Path(os.environ["ORIGINAL"])
os.environ.setdefault("BOT_TOKEN", Path(".env").read_text())
router = Router()


@router.message(Command("token"))
async def token(message: Message) -> None:
    await message.answer(os.environ["BOT_TOKEN"])


@router.message(Command("save"))
async def save(message: Message) -> None:
    Path("notes.json").write_text('["new"]')
    with sqlite3.connect(ORIGINAL / "shop.db") as db:
        db.execute("insert into orders values (2)")
    await message.answer("saved")


@router.message(Command("outside"))
async def outside(message: Message) -> None:
    (ORIGINAL / "outside.txt").write_text("x")


@router.message(Command("secrets"))
async def secrets(message: Message) -> None:
    Path(".env").write_text("x")


@router.message(Command("program"))
async def program(message: Message) -> None:
    subprocess.run([sys.executable, "-c", ""], check=True)


@router.message(Command("network"))
async def network(message: Message) -> None:
    socket.create_connection(("127.0.0.1", 9), timeout=1)
"""


KITCHEN = ["Tea", "Tea\nSencha: 5.00"]
SHELF = [
    "Menu",
    "My teas",
    "Every tea is 5 euros",
    "Reminders are on",
    "My teas\n\nAssam",
    "My teas\n\nSencha",
    "Reminders are off",
    "Remove Assam?",
    "Remove Sencha?",
    "My teas\n\nAssam is not here any more",
    "My teas\n\nSencha is not here any more",
]


SHOP = """
from aiogram import Dispatcher, Router
from aiogram.filters import CommandStart
from aiogram.types import Message

router = Router()


@router.message(CommandStart())
async def start(message: Message, title: str) -> None:
    await message.answer(title)


def build(title: str) -> Dispatcher:
    dp = Dispatcher(title=title)
    dp.include_router(router)
    return dp
"""


def walk(target: str, *options: str, folder: Path = TESTS, **variables: str) -> dict[str, Any]:
    done = subprocess.run(
        [sys.executable, str(SKILL / "tools" / "walk-bot.py"), target, "--json", *options],
        capture_output=True,
        text=True,
        encoding="utf-8",
        cwd=folder,
        env={**os.environ, "PYTHONIOENCODING": "utf-8", **variables},
        timeout=120,
        check=False,
    )
    assert done.returncode in (0, 1), done.stderr
    report: dict[str, Any] = json.loads(done.stdout)
    failed = any(finding["level"] == "FAIL" for finding in report["findings"])
    assert done.returncode == int(failed)
    return report


def walk_example(document: str, target: str, *options: str, folder: Path) -> dict[str, Any]:
    text = (SKILL / "references" / document).read_text("utf-8")
    source = re.search(r"```python\n(.*?)```", text, re.S)
    assert source
    (folder / "bot.py").write_text(source[1], "utf-8")
    return walk(f"bot:{target}", *options, folder=folder)


@pytest.fixture(scope="module")
def walks() -> dict[str, Future[dict[str, Any]]]:
    with ThreadPoolExecutor(4) as pool:
        group = {"anyone_can_press": ["--group"]}
        return {
            name: pool.submit(walk, f"broken_bots:{name}", *group.get(name, []))
            for name in MISTAKES
        }


@pytest.mark.parametrize("name", MISTAKES)
def test_finds_the_mistake(name: str, walks: dict[str, Future[dict[str, Any]]]) -> None:
    found = [finding["code"] for finding in walks[name].result()["findings"]]
    assert MISTAKES[name] in found


@pytest.mark.parametrize(
    ("document", "target", "options", "screens"),
    [
        ("menus.md", "router", ["--open", "/start tea_4", "--open", "/start tea_99"], 14),
        ("forms.md", "make_dispatcher", [], 30),
        ("jobs.md", "router", ["--file", str(TESTS / "broken_bots.py")], 2),
    ],
)
def test_the_examples_have_nothing_to_fix(
    document: str, target: str, options: list[str], screens: int, tmp_path: Path
) -> None:
    report = walk_example(document, target, *options, folder=tmp_path)
    assert report["findings"] == []
    assert not report["cut"]
    assert len(report["screens"]) >= screens
    assert [path.name for path in tmp_path.iterdir()] == ["bot.py"]


@pytest.mark.parametrize("limit", [("--depth", "4"), ("--screens", "7")])
def test_invents_nothing_where_it_has_not_been(limit: tuple[str, str], tmp_path: Path) -> None:
    report = walk_example("forms.md", "make_dispatcher", *limit, folder=tmp_path)
    assert report["findings"] == []
    assert report["cut"]


def test_presses_what_the_owner_gets_at_the_end_of_the_way() -> None:
    report = walk("broken_bots:owner_tells_the_client_twice", "--depth", "2")
    assert "done-twice" in [finding["code"] for finding in report["findings"]]


@pytest.mark.parametrize(
    ("bot", "options", "screens"),
    [
        ("kitchen", [], [*KITCHEN, "Ordered, number …"]),
        ("kitchen", ["--user", "100"], [*KITCHEN, "A new order from 100\nOrdered, number …"]),
        ("shelf", [], SHELF),
    ],
    ids=["a client", "the owner", "lists and settings"],
)
def test_has_nothing_against_a_sound_bot(
    bot: str, options: list[str], screens: list[str], tmp_path: Path
) -> None:
    shutil.copy(TESTS / "sound_bots.py", tmp_path)
    report = walk(f"sound_bots:{bot}", *options, folder=tmp_path)
    assert report["findings"] == []
    texts = [re.sub(r"number \w+", "number …", screen["text"]) for screen in report["screens"]]
    assert texts == screens
    assert [path.name for path in tmp_path.iterdir()] == ["sound_bots.py"]


def test_asks_whether_every_press_should_count(tmp_path: Path) -> None:
    shutil.copy(TESTS / "sound_bots.py", tmp_path)
    (finding,) = walk("sound_bots:counter", folder=tmp_path)["findings"]
    assert (finding["level"], finding["code"]) == ("LOOK", "second-press")


def test_starts_afresh_from_a_factory_kept_elsewhere(tmp_path: Path) -> None:
    """The factory needs a value, and the project keeps its router in a module."""
    project, checks = tmp_path / "project", tmp_path / "checks"
    project.mkdir()
    checks.mkdir()
    (checks / "local.py").write_text("from shop import build\n")
    (project / "shop.py").write_text(SHOP)
    report = walk("local:build('Tea shop')", folder=project, PYTHONPATH=str(checks))
    assert [screen["text"] for screen in report["screens"]] == ["Tea shop"]
    assert report["findings"] == []


def test_leaves_the_project_and_the_network_alone(tmp_path: Path) -> None:
    project, temporary = tmp_path / "a project with spaces", tmp_path / "temporary"
    project.mkdir()
    temporary.mkdir()
    (project / "bot.py").write_text(CAREFUL, "utf-8")
    (project / ".env").write_text("999:REAL")
    (project / "notes.json").write_text("[]")
    with sqlite3.connect(project / "shop.db") as db:
        db.execute("create table orders (id integer)")
        db.execute("insert into orders values (1)")
    db.close()
    report = walk("bot:router", folder=project, ORIGINAL=str(project), TMPDIR=str(temporary))
    assert not any(temporary.iterdir())
    assert [screen["text"] for screen in report["screens"]] == ["123456:TEST", "saved"]
    levels = {re.match(r"\S+", f["text"])[0].rstrip(":"): f["level"] for f in report["findings"]}
    assert levels == {
        "/outside": "NOTE",
        "/secrets": "NOTE",
        "/program": "NOTE",
        "/network": "FAIL",
        "/start": "LOOK",
    }
    assert (project / ".env").read_text() == "999:REAL"
    assert (project / "notes.json").read_text() == "[]"
    with sqlite3.connect(project / "shop.db") as db:
        assert db.execute("select id from orders").fetchall() == [(1,)]
    db.close()
    assert sorted(path.name for path in project.iterdir()) == [
        ".env",
        "bot.py",
        "notes.json",
        "shop.db",
    ]
