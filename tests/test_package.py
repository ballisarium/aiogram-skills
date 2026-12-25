"""Keep the skills, their metadata and the README in step."""

from __future__ import annotations

import json
import re
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).parents[1]
SKILLS = sorted(path.parent for path in ROOT.glob("skills/*/SKILL.md"))
NAMES = [skill.name for skill in SKILLS]
DOCUMENTS = [ROOT / "README.md", *sorted(ROOT.glob("skills/**/*.md"))]
LINK = re.compile(r"\]\((?!https?:|#)([^)#\s]+)(?:#[^)]*)?\)")
NEIGHBOUR = re.compile(r"\]\((?:\.\./)+(?:using-)?aiogram")


def without_code(text: str) -> str:
    return re.sub(r"```.*?```", "", text, flags=re.S)


@pytest.mark.parametrize("skill", SKILLS, ids=NAMES)
def test_a_skill_can_be_discovered(skill: Path) -> None:
    text = (skill / "SKILL.md").read_text("utf-8")
    front = yaml.safe_load(text.split("---\n")[1])
    assert front["name"] == skill.name
    assert re.fullmatch(r"[a-z0-9]+(-[a-z0-9]+)*", skill.name) and len(skill.name) <= 64
    assert front["description"].startswith("Use when") and len(front["description"]) <= 1024
    assert all(isinstance(value, str) for value in front["metadata"].values())
    assert len(text.splitlines()) < 500
    agent = yaml.safe_load((skill / "agents" / "openai.yaml").read_text("utf-8"))["interface"]
    assert f"${skill.name} " in agent["default_prompt"]
    assert agent["display_name"] and 25 <= len(agent["short_description"]) <= 64


@pytest.mark.parametrize("document", DOCUMENTS, ids=lambda path: str(path.relative_to(ROOT)))
def test_links_lead_to_files(document: Path) -> None:
    for target in LINK.findall(without_code(document.read_text("utf-8"))):
        assert (document.parent / target).exists(), target


def test_a_skill_works_without_its_neighbours() -> None:
    """A link to another skill is a hint, so the text around it says it may be missing."""
    for document in DOCUMENTS[1:]:
        before = ""
        for block in without_code(document.read_text("utf-8")).split("\n\n"):
            if NEIGHBOUR.search(block):  # a table is explained by the paragraph above it
                text = before if block.startswith("|") else block
                assert "if installed" in " ".join(text.lower().split()), block
            before = block


def test_the_plugin_and_the_readme_describe_every_skill() -> None:
    plugin = json.loads((ROOT / ".codex-plugin" / "plugin.json").read_text("utf-8"))
    readme = (ROOT / "README.md").read_text("utf-8")
    tools = [path for path in ROOT.glob("skills/*/tools/*.py") if not path.name.startswith("_")]
    counts = f"{len(SKILLS)} skills, optional examples and {len(tools)} Python tools"
    assert counts in plugin["interface"]["longDescription"]
    assert readme.count(f"{len(SKILLS)} Agent Skills") == 1
    for name in NAMES:
        assert f"(skills/{name}/SKILL.md)" in readme, name
