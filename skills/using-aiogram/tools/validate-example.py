#!/usr/bin/env python3
"""Check Python examples in trusted Markdown against installed aiogram.

Every fenced ``python`` block in a skill is checked. By default a block is
*executed* in a subprocess that blocks ordinary socket connections. This is not
a sandbox: even --no-run imports modules in the parent. The module runs
under a non-``__main__`` name, so an ``if __name__ == "__main__":`` guard keeps
``run_polling`` and friends from ever starting.

Per-block behaviour is set with an HTML comment on the line before the fence:

* ``<!-- example: run -->``    execute the block (this is the default)
* ``<!-- example: main -->``   execute it as a script, for a ``__main__`` block that is an
  offline check
* ``<!-- example: static -->`` syntax, imports, attributes and declared API calls
* ``<!-- example: skip -->``   syntax only; use for deliberate anti-patterns
"""

from __future__ import annotations

import argparse
import ast
import contextlib
import importlib
import importlib.util
import inspect
import re
import subprocess
import sys
import tempfile
import types
import typing
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))

from _common import EXIT_NOT_FOUND, EXIT_OK, ToolError, emit_json, instance_members, run

FENCE = re.compile(r"^```(?P<info>[^\n]*)$")
MARKER = re.compile(r"<!--\s*example:\s*(?P<mode>run|main|static|skip)\s*-->")
MODES = ("run", "main", "static", "skip")
FAKE_TOKEN = "123456:AAExampleTokenNotRealDoNotUse"
TIMEOUT_SECONDS = 60

# Executed inside the subprocess before the example. Blocks outbound sockets so a
# stray network call fails loudly instead of reaching Telegram.
PRELUDE = """
import runpy
import socket
import sys


class _BlockedSocket(socket.socket):
    def connect(self, *args, **kwargs):
        raise RuntimeError("network access is blocked while validating skill examples")

    def connect_ex(self, *args, **kwargs):
        raise RuntimeError("network access is blocked while validating skill examples")


socket.socket = _BlockedSocket
socket.create_connection = lambda *a, **k: (_ for _ in ()).throw(
    RuntimeError("network access is blocked while validating skill examples")
)

path, name = sys.argv[1:]
sys.argv = [path]
runpy.run_path(path, run_name=name)
"""


@dataclass
class Block:
    """One fenced Python block lifted out of a Markdown file."""

    path: Path
    line: int
    mode: str
    source: str

    @property
    def label(self) -> str:
        return f"{self.path}:{self.line}"


@dataclass
class Result:
    """Outcome of checking a single block."""

    block: Block
    status: str
    detail: str = ""


@dataclass
class Summary:
    """Aggregate outcome across every checked block."""

    results: list[Result] = field(default_factory=list)

    @property
    def failures(self) -> list[Result]:
        return [r for r in self.results if r.status == "FAIL"]

    def counts(self) -> dict[str, int]:
        counts: dict[str, int] = {}
        for result in self.results:
            counts[result.status] = counts.get(result.status, 0) + 1
        return counts


def extract(path: Path) -> list[Block]:
    """Pull every fenced ``python`` block out of a Markdown file."""
    blocks: list[Block] = []
    lines = path.read_text(encoding="utf-8").splitlines()
    index = 0
    pending_mode = "run"
    while index < len(lines):
        line = lines[index]
        marker = MARKER.search(line)
        if marker:
            pending_mode = marker.group("mode")
            index += 1
            continue
        match = FENCE.match(line)
        if not match:
            if line.strip():
                pending_mode = "run"
            index += 1
            continue

        info = match.group("info").strip()
        start = index + 1
        end = start
        while end < len(lines) and not lines[end].startswith("```"):
            end += 1
        if info.split()[0:1] == ["python"]:
            blocks.append(
                Block(
                    path=path,
                    line=index + 1,
                    mode=pending_mode,
                    source="\n".join(lines[start:end]) + "\n",
                )
            )
        pending_mode = "run"
        index = end + 1
    return blocks


def check_syntax(block: Block) -> str | None:
    """Compile the block; return an error string on failure."""
    try:
        compile(block.source, block.label, "exec")
    except SyntaxError as exc:
        return f"syntax error on block line {exc.lineno}: {exc.msg}"
    return None


def imported_names(source: str) -> list[tuple[str, str | None]]:
    """Collect ``(module, attribute)`` pairs for every import in the block."""
    pairs: list[tuple[str, str | None]] = []
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.Import):
            pairs.extend((alias.name, None) for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module and node.level == 0:
            pairs.extend((node.module, alias.name) for alias in node.names)
    return pairs


def check_imports(block: Block) -> str | None:
    """Verify that every imported module and name actually exists."""
    problems: list[str] = []
    for module_name, attribute in imported_names(block.source):
        try:
            module = importlib.import_module(module_name)
        except ImportError as exc:
            problems.append(f"cannot import module {module_name!r}: {exc}")
            continue
        if attribute is None or attribute == "*":
            continue
        if hasattr(module, attribute):
            continue
        if hasattr(module, "__path__") and importlib.util.find_spec(f"{module_name}.{attribute}"):
            continue
        problems.append(f"{module_name!r} has no attribute {attribute!r}")
    return "; ".join(problems) if problems else None


def _known_symbols(tree: ast.Module) -> dict[str, type]:
    """Track imported aiogram classes only when the snippet doesn't rebind the name."""
    symbols: dict[str, type] = {}
    rebound: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Name) and isinstance(node.ctx, ast.Store):
            rebound.add(node.id)
        elif isinstance(node, ast.arg):
            rebound.add(node.arg)
        elif isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef | ast.ClassDef):
            rebound.add(node.name)
        if not isinstance(node, ast.ImportFrom):
            continue
        if not node.module or node.module.partition(".")[0] != "aiogram" or node.level:
            continue
        try:
            module = importlib.import_module(node.module)
        except ImportError:
            continue
        for alias in node.names:
            obj = getattr(module, alias.name, None)
            if isinstance(obj, type):
                symbols[alias.asname or alias.name] = obj
    return {name: cls for name, cls in symbols.items() if name not in rebound}


def _model_fields(cls: type) -> dict[str, Any]:
    """The pydantic ``model_fields`` mapping of ``cls``, or an empty dict."""
    fields = getattr(cls, "model_fields", None)
    return fields if isinstance(fields, dict) else {}


def _allowed_types(annotation: Any) -> list[Any]:
    """Every type an annotation allows except ``None``, or nothing if one is unknown."""
    pending: list[Any] = [annotation]
    found: list[Any] = []
    while pending:
        annotation = pending.pop(0)
        annotation = getattr(annotation, "__value__", annotation)  # a named alias
        origin = typing.get_origin(annotation)
        if origin in (typing.Union, types.UnionType):
            pending += typing.get_args(annotation)
        elif origin is typing.Annotated:
            pending.append(typing.get_args(annotation)[0])
        elif isinstance(origin or annotation, type):
            found.append(annotation)
        else:
            return []
    return [kind for kind in found if kind is not type(None)]


def _value_types(cls: type, attribute: str) -> list[Any]:
    """What a model field or an annotated property holds. Nothing for a method or a guess."""
    if attribute in _model_fields(cls):
        return _allowed_types(_model_fields(cls)[attribute].annotation)
    member = inspect.getattr_static(cls, attribute, None)
    if isinstance(member, property) and member.fget:
        with contextlib.suppress(NameError, KeyError, TypeError):
            names = vars(importlib.import_module("aiogram"))  # they are imported for typing only
            hints = typing.get_type_hints(member.fget, localns=names)
            return _allowed_types(hints["return"])
    return []


def _class_of(kind: Any) -> type:
    """``list`` for ``list[PhotoSize]``, the class itself for a plain class."""
    found: type = typing.get_origin(kind) or kind
    return found


def _can_be_called(kind: Any) -> bool:
    return any("__call__" in vars(base) for base in _class_of(kind).__mro__)


def _item_types(kind: Any) -> list[Any]:
    """The types of the elements of a list. Nothing for other containers."""
    arguments = typing.get_args(kind)
    return _allowed_types(arguments[0]) if _class_of(kind) is list and arguments else []


def _is_position(index: ast.expr) -> bool:
    """Whether it is a number such as -1. A name can hold a slice, which gives a list."""
    with contextlib.suppress(ValueError):
        return isinstance(ast.literal_eval(index), int)
    return False


def _together(parts: list[list[Any]]) -> list[Any]:
    """All alternatives, or nothing as soon as one of them is unknown."""
    return [kind for part in parts for kind in part] if all(parts) else []


def _member_exists(cls: type, attribute: str) -> bool:
    """True when ``attribute`` is a real field, shortcut, or class member of ``cls``.

    Pydantic v2 keeps declared fields out of the class namespace, so ``hasattr`` alone
    reports false negatives for things like ``Message.text``. Check ``model_fields`` too.
    """
    if hasattr(cls, attribute) or attribute in instance_members(cls):
        return True
    return any(attribute in _model_fields(base) for base in cls.__mro__)


def _check_call(call: ast.Call, target: Any) -> str | None:
    """Check explicit arguments, without evaluating values or guessing unpacked data."""
    if inspect.isclass(target) and target.__module__.startswith("aiogram.methods."):
        args = call.args
    elif inspect.isfunction(target) and target.__module__.startswith(
        ("aiogram.client.bot", "aiogram.types.")
    ):
        args = [call.func, *call.args]  # placeholder for self on an unbound method
    else:
        return None
    if any(isinstance(arg, ast.Starred) for arg in call.args):
        return None
    try:
        signature = inspect.signature(target)
    except (TypeError, ValueError):
        return None
    # Both TelegramMethod and shortcuts can swallow typos via **extra_data / **kwargs.
    # Examples should use parameters declared by the installed version.
    declared = signature.replace(
        parameters=[
            p for p in signature.parameters.values() if p.kind != inspect.Parameter.VAR_KEYWORD
        ]
    )
    kwargs = {kw.arg: kw.value for kw in call.keywords if kw.arg is not None}
    bind = declared.bind if len(kwargs) == len(call.keywords) else declared.bind_partial
    try:
        bind(*args, **kwargs)
    except TypeError as exc:
        return f"{target.__qualname__} (block line {call.lineno}): {exc}"
    return None


def check_attributes(block: Block) -> str | None:
    """Verify method models and calls on aiogram-annotated parameters.

    Handler bodies are not executed by :func:`execute` -- the decorator only registers
    them -- so a typo like ``message.answr(...)`` would otherwise slip through. This
    resolves each parameter annotated with an imported aiogram class and checks every
    attribute read against the real class, also behind fields and list items such as
    ``message.photo[-1].file_id``. A field that can hold several classes, such as
    ``CallbackQuery.message``, needs the attribute on one of them. Parameters that are
    reassigned inside the function are skipped, so shadowing cannot produce a false positive.
    """
    tree = ast.parse(block.source)
    symbols = _known_symbols(tree)
    if not symbols:
        return None

    problems: list[str] = []
    for node in ast.walk(tree):
        if (
            isinstance(node, ast.Call)
            and isinstance(node.func, ast.Name)
            and (error := _check_call(node, symbols.get(node.func.id)))
        ):
            problems.append(error)
        if not isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef):
            continue

        typed: dict[str, type] = {}
        arguments = [*node.args.posonlyargs, *node.args.args, *node.args.kwonlyargs]
        for argument in arguments:
            annotation = argument.annotation
            if isinstance(annotation, ast.Name) and annotation.id in symbols:
                typed[argument.arg] = symbols[annotation.id]
        if not typed:
            continue

        for inner in ast.walk(node):
            # Don't guess past a reassignment or a nested function's own parameter.
            if isinstance(inner, ast.Name) and isinstance(inner.ctx, ast.Store):
                typed.pop(inner.id, None)
            if isinstance(inner, ast.arg) and inner not in arguments:
                typed.pop(inner.arg, None)

            # isinstance() narrowing means later attribute access is against the
            # narrowed type, not the annotation. Stop tracking rather than guess.
            if (
                isinstance(inner, ast.Call)
                and isinstance(inner.func, ast.Name)
                and inner.func.id == "isinstance"
                and inner.args
                and isinstance(inner.args[0], ast.Name)
            ):
                typed.pop(inner.args[0].id, None)

        calls = {id(call.func): call for call in ast.walk(node) if isinstance(call, ast.Call)}
        for inner in ast.walk(node):
            if not isinstance(inner, ast.Attribute):
                continue

            # Take `a.b[0].c` apart into its base name and the steps after it.
            steps: list[ast.Attribute | ast.Subscript] = []
            cursor: ast.expr = inner
            while isinstance(cursor, ast.Attribute | ast.Subscript):
                steps.insert(0, cursor)
                cursor = cursor.value
            if not isinstance(cursor, ast.Name) or cursor.id not in typed:
                continue

            kinds: list[Any] = [typed[cursor.id]]
            for step in steps:
                if isinstance(step, ast.Subscript):
                    if not isinstance(step.slice, ast.Slice):
                        items = [_item_types(kind) for kind in kinds]
                        kinds = _together(items) if _is_position(step.slice) else []
                    continue
                where = f"(block line {step.lineno})"
                classes = [_class_of(kind) for kind in kinds]
                owners = [cls for cls in classes if _member_exists(cls, step.attr)]
                if not owners:
                    if classes:
                        names = " or ".join(cls.__name__ for cls in classes)
                        path = ast.unparse(step)
                        problems.append(f"{node.name}(): {path} does not exist on {names} {where}")
                    break  # nothing here, or not known; stop rather than guess
                kinds = _together([_value_types(cls, step.attr) for cls in owners])
                if step is inner and (call := calls.get(id(inner))):
                    if kinds and not any(map(_can_be_called, kinds)):
                        path = ast.unparse(step)
                        problems.append(f"{node.name}(): {path} is a value, not a method {where}")
                    errors = [_check_call(call, getattr(cls, step.attr, None)) for cls in owners]
                    problems += [error for error in errors[:1] if error and all(errors)]
    return "; ".join(dict.fromkeys(problems)) if problems else None


def execute(block: Block) -> str | None:
    """Run the block in a subprocess with networking blocked."""
    with tempfile.TemporaryDirectory() as tmp:
        example = Path(tmp) / "example.py"
        example.write_text(block.source, encoding="utf-8")
        driver = Path(tmp) / "driver.py"
        driver.write_text(PRELUDE, encoding="utf-8")
        name = "__main__" if block.mode == "main" else "__skill_example__"
        try:
            completed = subprocess.run(
                [sys.executable, str(driver), str(example), name],
                capture_output=True,
                text=True,
                timeout=TIMEOUT_SECONDS,
                cwd=tmp,
                env=_child_env(),
                check=False,
            )
        except subprocess.TimeoutExpired:
            return f"execution exceeded {TIMEOUT_SECONDS}s (did the example start polling?)"
    if completed.returncode == 0:
        return None
    tail = (completed.stderr or completed.stdout).strip().splitlines()
    return "\n".join(tail[-12:]) if tail else f"exited with code {completed.returncode}"


def _child_env() -> dict[str, str]:
    """Replace common token variables. Not a security boundary for untrusted examples."""
    import os

    env = {
        key: value
        for key, value in os.environ.items()
        if not key.endswith(("TOKEN", "SECRET", "KEY", "PASSWORD"))
    }
    env["BOT_TOKEN"] = FAKE_TOKEN
    env["TELEGRAM_BOT_TOKEN"] = FAKE_TOKEN
    env["PYTHONPATH"] = os.pathsep.join([*sys.path[:1], env.get("PYTHONPATH", "")]).strip(
        os.pathsep
    )
    return env


def check(block: Block) -> Result:
    """Apply the checks appropriate to the block's mode."""
    syntax_error = check_syntax(block)
    if syntax_error:
        return Result(block, "FAIL", syntax_error)
    if block.mode == "skip":
        return Result(block, "SKIPPED", "syntax only (marked skip)")

    import_error = check_imports(block)
    if import_error:
        return Result(block, "FAIL", import_error)

    attribute_error = check_attributes(block)
    if attribute_error:
        return Result(block, "FAIL", attribute_error)

    if block.mode == "static":
        return Result(block, "PASS", "syntax + imports + attributes + calls (marked static)")

    runtime_error = execute(block)
    if runtime_error:
        return Result(block, "FAIL", runtime_error)
    return Result(block, "PASS", "syntax + imports + attributes + calls + execution")


def collect(paths: list[Path]) -> list[Path]:
    """Expand directories into the Markdown files they contain."""
    files: list[Path] = []
    for path in paths:
        if path.is_dir():
            files.extend(sorted(p for p in path.rglob("*.md") if ".venv" not in p.parts))
        elif path.suffix == ".md":
            files.append(path)
        else:
            raise ToolError(f"not a Markdown file or directory: {path}")
    if not files:
        raise ToolError("no Markdown files found in the given paths")
    return files


def main() -> int:
    parser = argparse.ArgumentParser(
        prog="validate-example.py",
        description=(
            "Extract fenced python blocks from trusted Markdown and verify them against the "
            "installed aiogram: syntax, imports, declared API calls, and (by default) execution "
            "in a subprocess. Not a sandbox: even --no-run imports modules. Exits 1 on failure."
        ),
        epilog=(
            "block modes, set with an HTML comment above the fence:\n"
            "  <!-- example: run -->     execute the block (default)\n"
            "  <!-- example: main -->    execute it as a script, for an offline self-check\n"
            "  <!-- example: static -->  check imports and API usage without execution\n"
            "  <!-- example: skip -->    syntax only, for deliberate anti-patterns\n"
            "\n"
            "examples:\n"
            "  python using-aiogram/tools/validate-example.py .\n"
            "  python using-aiogram/tools/validate-example.py aiogram-callback-data/SKILL.md -v"
        ),
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument("paths", nargs="+", type=Path, help="Markdown files or directories")
    parser.add_argument("--json", action="store_true", help="emit a machine-readable report")
    parser.add_argument(
        "-v", "--verbose", action="store_true", help="print every block, not just failures"
    )
    parser.add_argument(
        "--no-run",
        action="store_true",
        help="check 'run' and 'main' blocks without executing them (fast pre-check)",
    )
    args = parser.parse_args()

    blocks: list[Block] = []
    for path in collect(args.paths):
        blocks.extend(extract(path))

    if args.no_run:
        blocks = [
            Block(b.path, b.line, "skip" if b.mode == "skip" else "static", b.source)
            for b in blocks
        ]

    summary = Summary([check(block) for block in blocks])

    if args.json:
        emit_json(
            {
                "counts": summary.counts(),
                "results": [
                    {
                        "file": str(r.block.path),
                        "line": r.block.line,
                        "mode": r.block.mode,
                        "status": r.status,
                        "detail": r.detail,
                    }
                    for r in summary.results
                ],
            }
        )
        return EXIT_NOT_FOUND if summary.failures else EXIT_OK

    for result in summary.results:
        if result.status == "FAIL" or args.verbose:
            print(f"{result.status:8} {result.block.label}  [{result.block.mode}]")
            if result.detail and (args.verbose or result.status == "FAIL"):
                for line in result.detail.splitlines():
                    print(f"         {line}")

    counts = summary.counts()
    print()
    print(
        f"{len(summary.results)} block(s): "
        + ", ".join(f"{count} {status}" for status, count in sorted(counts.items()))
    )
    return EXIT_NOT_FOUND if summary.failures else EXIT_OK


if __name__ == "__main__":
    run(main)
