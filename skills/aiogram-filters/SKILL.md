---
name: aiogram-filters
description: >
  Use when matching aiogram 3 commands, /start deep links, text, media, chat membership
  or custom conditions with F, Command, StateFilter, MagicData or BaseFilter. For a matching
  handler shadowed by another use aiogram-routing.
metadata:
  aiogram: "3.34.0"
  bot_api: "10.5"
  magic_filter: "1.0.12"
  python: ">=3.11,<3.16"
  source: https://github.com/aiogram/aiogram
  documentation: https://docs.aiogram.dev/en/v3.34.0/dispatcher/filters/index.html
  verified: "2026-12-18"
---

# Match the event, then inject the value

- Pass filters as positional arguments. Separate filters mean AND. A non-empty
  dict matches and injects its entries by name; `{}` rejects. Old decorator keywords
  such as `commands=`, `state=` and `content_types=` are not 3.x filters.
- Import `F` from `aiogram`. For magic expressions use parentheses, `&`, `|`, `~` and
  `.in_(...)`, not Python boolean operators. Pass `Command("x"), F.text` separately;
  don't combine a magic expression and a filter object with `&`.
- `.as_("key")` captures a value, **not** a permission check. Even `False` can be
  injected. Keep the predicate separate: `F.from_user.id == owner_id, F.text.as_("text")`.
  Use `MagicData` for workflow data rather than event attributes.
- Use `async def` for async checks. A sync wrapper returning a coroutine could
  incorrectly pass on older versions; 3.33+ raises `TypeError`. Test a denied case.
- `F.text` includes commands. `Command` also checks captions and validates bot mentions
  by default. Use `StateFilter(None)` for idle only; it also passes without an FSM context.
  A membership transition such as
  `ChatMemberUpdatedFilter(IS_NOT_MEMBER >> IS_MEMBER)` needs the correct observer and rights.

## Route a start payload before the fallback

```python
from aiogram import Router
from aiogram.filters import CommandObject, CommandStart
from aiogram.types import Message

router = Router()

@router.message(CommandStart(deep_link=True))
async def start_with_payload(message: Message, command: CommandObject) -> None:
    await message.answer(f"payload: {command.args}", parse_mode=None)

@router.message(CommandStart())
async def start(message: Message) -> None:
    await message.answer("started")
```

For encoded links pair `deep_link=True` with `deep_link_encoded=True`; don't decode
`command.args` again. Validate the decoded value: characters outside the alphabet are
skipped. Try plain, valid and malformed inputs on the installed release.
Use a fake bot for mentions: the filter can fetch the bot's usernames.

[Filters](https://docs.aiogram.dev/en/v3.34.0/dispatcher/filters/index.html) ·
[Command](https://docs.aiogram.dev/en/v3.34.0/dispatcher/filters/command.html) ·
[Magic filters](https://docs.aiogram.dev/en/v3.34.0/dispatcher/filters/magic_filters.html) ·
[Version changes](https://docs.aiogram.dev/en/v3.34.0/changelog.html)
