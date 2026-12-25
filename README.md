# aiogram-skills

17 Agent Skills that help Codex, Claude Code and other coding agents build Telegram bots with
aiogram 3. Ask for a bot in your own words. The agent decides what people will see and press,
checks its code against the aiogram you have installed and walks through the finished bot
offline before handing it over.

## Install

In Codex:

```sh
codex plugin marketplace add ballisarium/aiogram-skills
codex plugin add aiogram-skills@aiogram-skills
```

Start a new session in an empty folder or in your bot's project and ask, for example:

> Make a Telegram bot for booking a haircut. People choose a service and a time, leave their
> name and can change their mind.

The bot needs Python 3.11 or newer. A token is needed only to start it, not to install or test
anything.

<details>
<summary><b>Claude Code and other agents, one project, one skill, Windows</b></summary>

With Node.js, [`skills`](https://github.com/vercel-labs/skills) puts the same folders where your
agent looks for them:

```sh
npx skills add ballisarium/aiogram-skills --skill "*" -a claude-code
npx skills add ballisarium/aiogram-skills --skill "*" -a claude-code -g
npx skills add ballisarium/aiogram-skills --skill aiogram-bot-logic -a claude-code
```

The first command installs the set for the current project, the second for all your projects,
the third only one skill. Use `-a codex` for Codex, or leave `-a` out to choose. The commands
need no POSIX shell. Add `--copy` where links need extra rights, as they do on Windows; this
set has not been tested there yet.

</details>

<details>
<summary><b>By hand, from a Git checkout</b></summary>

Copy the folders you want from `skills/`, each with everything inside, or link them so that
`git pull` updates them:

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
  link="$target/$(basename "$dir")"
  [ -e "$link" ] || [ -L "$link" ] || ln -s "$dir" "$link"
done
```

The loop is for a POSIX shell and leaves existing entries alone. Don't commit links to your
home directory into a shared repository. To install a checkout as a Codex plugin, pass its
directory instead of `ballisarium/aiogram-skills`.

</details>

<details>
<summary><b>Update and remove</b></summary>

| Installed with | Update | Remove |
|---|---|---|
| Codex plugin | `codex plugin marketplace upgrade aiogram-skills` | `codex plugin remove aiogram-skills@aiogram-skills` and `codex plugin marketplace remove aiogram-skills` |
| `npx skills` | `npx skills update` | `npx skills remove` and choose |
| Links | `git -C "$repo" pull`, then the loop again for new skills | Delete the links, then the checkout |

Start a new session afterwards. Use one installation method at a time, otherwise every skill
is listed twice.

</details>

## What the agent does with it

It keeps the bot as small as the request: `/ping` stays one handler, a shop gets a catalogue
and a way back to the same page. Prices, hours and rules stay your decision, so it asks or
marks them as demo data. Then it runs the [walk](skills/aiogram-bot-logic/tools/walk-bot.py),
which uses the bot like a person in a hurry and prints a map with what goes wrong:

```text
  6  Teas, page 2
       [Assam] → 7
       [Keemun] → 8
       [Back] → 2
  7  Assam
       [Back] → 2

FAIL  done-twice: [Order] on 1 “Tea shop”: two quick presses add to orders twice
FAIL  wrong-way-back: [Assam] on 6 “Teas, page 2” opens 7 “Assam”, but [Back] there leads to 2 “Teas, page 1” (and 1 more like it)
```

The walk works on a copy of the project, replaces Telegram with a stand-in and refuses network
connections. The map quotes the bot, so use test data if its database holds real people's
records. After a change ask the agent to walk the bot again, or do it yourself from the bot's
folder, with the bot's Python and the path to the installed skill or a checkout:

```sh
python path/to/aiogram-bot-logic/tools/walk-bot.py bot:make_dispatcher
```

## Ask about what you see

- “Make a catalogue with photos. Back should return to the same page.”
- “Why does /cancel get saved as the user's name?”
- “This button keeps spinning. Make a second tap harmless.”
- “Walk through my bot and tell me where people get stuck.”

| Task | Guides |
|---|---|
| A new bot, menus, forms, Back, repeated taps | [bot logic](skills/aiogram-bot-logic/SKILL.md) |
| Startup, exact API calls, migration from 2.x | [using-aiogram](skills/using-aiogram/SKILL.md) |
| Wrong handler, command or missing dependency | [routing](skills/aiogram-routing/SKILL.md) · [filters](skills/aiogram-filters/SKILL.md) · [middlewares](skills/aiogram-middlewares/SKILL.md) |
| Lost, mixed or stuck answers | [FSM](skills/aiogram-fsm/SKILL.md) · [Scenes](skills/aiogram-scenes/SKILL.md) |
| Button layout, spinning taps and formatting | [keyboards](skills/aiogram-keyboards/SKILL.md) · [callback data](skills/aiogram-callback-data/SKILL.md) · [formatting](skills/aiogram-formatting/SKILL.md) |
| Documents, photo batches and partial output | [files](skills/aiogram-files/SKILL.md) · [media groups](skills/aiogram-media-groups/SKILL.md) · [streaming](skills/aiogram-streaming/SKILL.md) |
| Missing updates, failed requests or flood control | [webhooks](skills/aiogram-webhooks/SKILL.md) · [errors](skills/aiogram-errors/SKILL.md) · [rate limits](skills/aiogram-rate-limits/SKILL.md) |
| Offline reproduction | [testing](skills/aiogram-testing/SKILL.md) |

## If the agent doesn't pick a skill

Which skill is used depends on the agent and the model. Check that `/skills` lists
`using-aiogram` and `aiogram-…`, and start a new session if it doesn't. If the project doesn't
show its framework, mention aiogram. To name a skill yourself, write `$aiogram-bot-logic` in
Codex or `/aiogram-bot-logic` in [Claude Code](https://code.claude.com/docs/en/skills); plugin
names may be prefixed.

[Codex CLI 0.176+](https://learn.chatgpt.com/docs/build-skills) shows the model only names and
locations at first. `codex -c features.omit_skill_descriptions=false` adds the descriptions for
one session and costs more context. For a project that only contains a bot, a line in its agent
instructions does the same:

> This is a Telegram bot on aiogram 3. Start with the using-aiogram skill, and with aiogram-bot-logic for menus, forms and navigation.

## For developers: check the installed API

The agent runs these helpers itself. They are useful on their own when you write the code. The
guides are written for [aiogram 3.34.0](https://docs.aiogram.dev/en/v3.34.0/changelog.html)
and [Telegram Bot API 10.5](https://core.telegram.org/bots/api). It isn't a requirement to
upgrade a bot. Use the project's Python, not an unrelated global installation. Some APIs,
especially Scenes and the
[test toolkit](https://docs.aiogram.dev/en/v3.34.0/dispatcher/testing.html), vary between
releases.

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
and calls on typed bot and event parameters, including `query.message`. It can catch
a typo like `reply_makrup` even when a shortcut accepts extra keywords. It can't infer
dynamic arguments, verify server rules or exercise handlers. For that last step, use the
[offline tests](skills/aiogram-testing/SKILL.md).

To change the skills themselves, run `python -m pytest tests` with aiogram, pytest,
pytest-asyncio and PyYAML installed.

[MIT licence](LICENSE)
