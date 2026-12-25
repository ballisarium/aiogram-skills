"""What the example checker has to catch, because handler bodies are not executed."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import pytest

TOOL = Path(__file__).parents[1] / "skills" / "using-aiogram" / "tools" / "validate-example.py"
HANDLER = """
from aiogram.methods import SendMessage
from aiogram.types import CallbackQuery, Message


async def tap(query: CallbackQuery, message: Message) -> None:
    {line}
"""


def validate(tmp_path: Path, source: str, marker: str = "run") -> tuple[int, str]:
    document = tmp_path / "example.md"
    document.write_text(f"<!-- example: {marker} -->\n```python\n{source}\n```\n", "utf-8")
    command = [sys.executable, str(TOOL), str(document), "-v"]
    done = subprocess.run(command, capture_output=True, text=True, encoding="utf-8", check=False)
    return done.returncode, done.stdout


@pytest.mark.parametrize(
    ("line", "complaint"),
    [
        ("await query.message.edit_txt('x')", "edit_txt does not exist on Message or"),
        ("await query.message.edit_text('x', reply_makrup=None)", "'reply_makrup'"),
        ("await message.answer(message.photo.file_id)", "file_id does not exist on list"),
        ("await message.answer(message.photo[-1].file_ide)", "file_ide does not exist on Photo"),
        ("await message.bot.send_mesage(1, 'x')", "send_mesage does not exist on Bot"),
        ("await message.answer(message.chat.id())", "message.chat.id is a value, not a method"),
    ],
)
def test_reports_a_typo_behind_a_nested_field(tmp_path: Path, line: str, complaint: str) -> None:
    code, output = validate(tmp_path, HANDLER.format(line=line))
    assert code == 1
    assert complaint in output


@pytest.mark.parametrize(
    "line",
    [
        "await query.message.edit_text(query.data.upper(), reply_markup=None)",
        "await query.message.answer(message.photo[-1].file_id)",
        "await message.answer(message.reply_to_message.date.isoformat())",
        "await message.answer(message.photo[1:][0].file_id.upper())",
        "message.photo[LARGEST].reverse()",
        "await message.bot(SendMessage(chat_id=message.chat.id, text=message.html_text))",
    ],
)
def test_accepts_what_one_of_the_possible_classes_has(tmp_path: Path, line: str) -> None:
    code, output = validate(tmp_path, HANDLER.format(line=line))
    assert code == 0, output


def test_runs_a_marked_self_check(tmp_path: Path) -> None:
    source = (
        "import sys\nif __name__ == '__main__':\n"
        "    raise SystemExit(f'the check failed with {sys.argv[1:]}')"
    )
    assert validate(tmp_path, source)[0] == 0
    code, output = validate(tmp_path, source, marker="main")
    assert code == 1
    assert "the check failed with []" in output
