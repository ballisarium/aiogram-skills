# aiogram-skills

16 Agent Skills for writing, debugging and reviewing Telegram bots with aiogram 3.
Ask about the bot in your own words. The agent can pick a short guide for the task,
check the actual Python API and open a runnable example only when needed.

## Install

Choose **one** installation method. No bot token or running Telegram service is required.

### Codex plugin

```sh
codex plugin marketplace add ballisarium/aiogram-skills
codex plugin add aiogram-skills@aiogram-skills
```

Start a fresh session in your bot project. Check `/skills` for `using-aiogram` and
`aiogram-…` entries. For a local checkout, pass its directory instead of
`ballisarium/aiogram-skills` to the first command.

### Skill folders (Codex, Claude Code and compatible agents)

Clone once, then link the folders into your agent's skills directory. This example
uses a POSIX shell and leaves existing entries untouched. Set `target` to the location
you want from the table.

| Scope | Codex | Claude Code |
|---|---|---|
| All your projects | `$HOME/.agents/skills` | `$HOME/.claude/skills` |
| Current bot project | `.agents/skills` | `.claude/skills` |

```sh
repo="$HOME/.local/share/aiogram-skills"
target="$HOME/.agents/skills"
git clone https://github.com/ballisarium/aiogram-skills.git "$repo"
mkdir -p "$target"
for dir in "$repo"/skills/*; do
  [ -f "$dir/SKILL.md" ] || continue
  link="$target/$(basename "$dir")"
  if [ ! -e "$link" ] && [ ! -L "$link" ]; then
    ln -s "$dir" "$link"
  fi
done
```

If you already have a checkout, skip the clone and set `repo` to its absolute path.
For one skill, copy its entire folder, including references, instead of linking the
whole set. The guides work independently. The optional Python tools live in
`using-aiogram`. Don't commit links to a personal home directory into a shared repo.

## Try it

In a project that imports aiogram, ask for something concrete:

- “Why does /cancel get saved as the user's name?”
- “This button keeps spinning. Make a second tap harmless.”
- “Test the order flow without contacting Telegram.”

Selection depends on the host and the model. If the framework isn't visible, mention
aiogram. To pick a guide explicitly, use `$` in Codex (plugin names may be prefixed)
or `/aiogram-fsm` in [Claude Code](https://code.claude.com/docs/en/skills).

[Codex CLI 0.176+](https://learn.chatgpt.com/docs/build-skills) initially shows the
model names and locations by default. To also include descriptions for one session,
start with `codex -c features.omit_skill_descriptions=false`. This costs more context.
For an aiogram-only project, you can instead add a hint to the project's agent instructions:

> For this Telegram bot, use the relevant aiogram skill. Start with using-aiogram for startup, migrations or problems spanning several handlers.

## Choose by symptom

| Task | Guides |
|---|---|
| Start a bot, review the API or migrate from 2.x | [using-aiogram](skills/using-aiogram/SKILL.md) |
| Wrong handler, command or missing dependency | [routing](skills/aiogram-routing/SKILL.md) · [filters](skills/aiogram-filters/SKILL.md) · [middlewares](skills/aiogram-middlewares/SKILL.md) |
| Forms, cancellation and navigation | [FSM](skills/aiogram-fsm/SKILL.md) · [Scenes](skills/aiogram-scenes/SKILL.md) |
| Menus, repeated taps and entities | [keyboards](skills/aiogram-keyboards/SKILL.md) · [callback data](skills/aiogram-callback-data/SKILL.md) · [formatting](skills/aiogram-formatting/SKILL.md) |
| Documents, photo batches and partial output | [files](skills/aiogram-files/SKILL.md) · [media groups](skills/aiogram-media-groups/SKILL.md) · [streaming](skills/aiogram-streaming/SKILL.md) |
| Missing updates, failed requests or flood control | [webhooks](skills/aiogram-webhooks/SKILL.md) · [errors](skills/aiogram-errors/SKILL.md) · [rate limits](skills/aiogram-rate-limits/SKILL.md) |
| Offline reproduction | [testing](skills/aiogram-testing/SKILL.md) |

## Check the installed API

The reference baseline is [aiogram 3.34.0](https://docs.aiogram.dev/en/v3.34.0/changelog.html)
and [Telegram Bot API 10.5](https://core.telegram.org/bots/api). It isn't a requirement to
upgrade a bot. Use the project's Python, not an unrelated global installation.
Some APIs, especially Scenes and the [test toolkit](https://docs.aiogram.dev/en/v3.34.0/dispatcher/testing.html),
vary between releases.

From a checkout, with the bot's environment active:

```sh
tools=skills/using-aiogram/tools
python "$tools/check-version.py"
python "$tools/get-method.py" sendMessage
python "$tools/get-type.py" CallbackQuery
python "$tools/get-type.py" Message --shortcut answer
python "$tools/get-filter.py" CommandStart
python "$tools/get-router-api.py" --observer callback_query
python "$tools/get-exception.py" TelegramRetryAfter
python "$tools/search-source.py" resolve_used_update_types
```

`check-version.py` exits 1 for a different baseline, not a broken bot. A failed
lookup also exits 1; an unavailable aiogram import exits 3 for inspection tools.
Compare the bot method signature with the method model: a field with a model
default can still be required by the Python call or by Telegram.

To check the bundled examples, run `python "$tools/validate-example.py" skills`.
Use trusted Markdown only: this imports modules and runs Python blocks. It isn't
a sandbox. The full set includes optional Redis and pytest examples.

`--no-run` still resolves imports and checks declared arguments of method models
and direct calls on typed bot and event parameters. It can catch a typo like
`reply_makrup` even when a shortcut accepts extra keywords. It can't infer dynamic
arguments, verify server rules or exercise handlers. For that last step, use the
[offline tests](skills/aiogram-testing/SKILL.md).

[MIT licence](LICENSE)
