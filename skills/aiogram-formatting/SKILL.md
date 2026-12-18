---
name: aiogram-formatting
description: >
  Use when aiogram 3 messages or captions need formatting, escaping or localisation,
  or Telegram reports “can't parse entities”. Covers HTML, MarkdownV2, parse_mode,
  custom emoji and UTF-16 offsets, not keyboard layout.
metadata:
  aiogram: "3.34.0"
  bot_api: "10.5"
  python: ">=3.11,<3.16"
  source: https://github.com/aiogram/aiogram
  documentation: https://docs.aiogram.dev/en/v3.34.0/utils/formatting.html
  verified: "2026-12-18"
---

# Format the final message, not isolated fragments

Check the bot's defaults and the exact send **and edit** methods. Pick one representation
for each field. Omitting `parse_mode` can inherit a default; `parse_mode=None` disables it.

- **Plain text:** pass the original string and `parse_mode=None`. Don't HTML-escape it.
- **Entities:** use `Text` and nodes such as `Bold`. Untrusted text stays literal.
  `as_kwargs()` sets `text`, `entities` and by default `parse_mode=None`;
  for captions use the keys below, or `as_caption_kwargs()` on 3.20+. Don't pass
  duplicate keywords.
- **Existing templates:** keep the project's syntax. Escape dynamic text with
  `aiogram.html.quote` for HTML or `aiogram.md.quote` for ordinary MarkdownV2 text.
  Code and link destinations have different rules. Never escape the complete template
  or assume arbitrary Markdown from a model is valid MarkdownV2.

```python
from aiogram.utils.formatting import Bold, Text

content = Text("🍏 ", Bold("A&B <1>"))
args = content.as_kwargs()
assert args["text"] == "🍏 A&B <1>"
assert args["parse_mode"] is None
assert args["entities"][0].offset == 3
caption = content.as_kwargs(text_key="caption", entities_key="caption_entities")
assert caption["caption"] == args["text"]
assert caption["caption_entities"] == args["entities"]
```

Telegram entity offsets and lengths use **UTF-16 code units**, not Python indices.
Read an incoming span with `entity.extract_from(source)` on the original text or caption.
After translation, truncation or splitting, rebuild entities on each final piece.
Keep emoji sequences intact and check method-specific length limits after parsing.
For custom emoji, include a valid fallback emoji and verify that the bot and
destination qualify under Telegram's [formatting rules](https://core.telegram.org/bots/api#formatting-options).

Try a name containing `<&`, a non-BMP emoji and a translation that moves a placeholder.
Check text, entities and inherited defaults. Local construction alone doesn't prove
that Telegram accepts every tag or that a client renders it as intended.

[Formatting](https://docs.aiogram.dev/en/v3.34.0/utils/formatting.html) ·
[Defaults](https://docs.aiogram.dev/en/v3.34.0/api/defaults.html) ·
[Telegram syntax](https://core.telegram.org/bots/api#formatting-options)
