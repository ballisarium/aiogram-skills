---
name: aiogram-bot-logic
description: >
  Use when deciding what an aiogram 3 bot says and does: a new bot from a short request, menus,
  Back and Cancel, catalogues, bookings, orders, surveys, settings, slow jobs, double taps.
  Includes an offline walk through the finished bot. Not for Telethon or python-telegram-bot.
metadata:
  aiogram: "3.34.0"
  bot_api: "10.5"
  python: ">=3.11,<3.16"
  source: https://github.com/aiogram/aiogram
  documentation: https://docs.aiogram.dev/en/v3.34.0/
  verified: "2026-12-25"
---

# Build for a person in a hurry

They read half the text, tap twice, change their mind, send a photo where you expect a name
and return to last week's message. Telegram gives them no back gesture and no undo, so the
bot has to. It is finished when that person gets what they came for.

## Keep it the size of the request

| Asked for | Usually enough | Not unless asked |
|---|---|---|
| One command or fact | one handler, one reply | menu, states, database |
| Hours, address, FAQ | one screen; a menu for many topics | accounts, admin panel |
| Catalogue, search | list → card → back to the same page | cart, favourites, payment |
| Survey, application | questions → summary → sent to someone real | language choice, statistics |
| Booking, order | choice → details → summary → a record they can find and change; the owner is told | payment, reminders |
| File or long job | accepted → honest status → result or reason | percentages, queue, Redis |
| Group helper | answers when called, checks who tapped | private-chat menu |

Prices, hours, addresses, roles, retention, payment and cancellation terms belong to the
owner. If one of them blocks you, ask that one question and build the rest. Keep invented
values in one place, marked as demo data, and tell the owner about them.

An order, booking or application nobody hears about is not finished. Send it to the owner's
chat, with its ID in the settings, or say plainly that this part is missing. When people wait
for the owner to confirm, finish or refuse something, put those buttons under that message and
tell the person about the new status. That needs no admin panel.

## Write the words before the code

List every screen for yourself: how people get there, what it says, where each button leads,
what is saved and what happens if that fails. Commands, notifications, deep links and old
messages are entries too.

- Use the language of the people who will write to the bot, in short plain sentences.
- Ask one thing at a time and show the format: “Your phone? For example, +1 555 010 0199.”
  An error says what to change.
- Name a button after its result: “Book it”, not “OK”. Mark the current choice.
- Back, Menu, Cancel, Close and “Cancel my visit” are five different actions.

## House rules

1. Back opens the screen the person came from: same page, filter and order. The first screen
   has none.
2. Every tap and message gets a visible reply; every tap exactly one `answer()`.
3. Nothing typed is lost. An error, /help or a correction keeps the other answers; a changed
   answer drops only those that depended on it.
4. Two taps do it once, and both show the same result.
5. “Done” comes after saving. If that reply is lost, the next tap finds the record.
6. An old button still tells the truth or opens the current screen. It never touches a newer
   draft.
7. Empty, full, expired and failed screens offer the next step.
8. Ask “Are you sure?” only when there is no way back.

## Build it

Keep a screen's address in its buttons, not in FSM data, and draw every screen in one function
from that address and current data. Use FSM only for a form, with commands before text
handlers. Edit the message to navigate; send a new one for a result worth keeping. Put the bot
together in one function, `make_dispatcher()`, with new routers on every call: the start
command, the tests and the walk all use it. Open the example you need:

- [Catalogue with a way back](references/menus.md): pages, cards, photos, links to one item.
- [Form with corrections](references/forms.md): steps, summary, one safe confirm.
- [Files and slow work](references/jobs.md): status, Stop, the result or the reason.
- [What people do next](references/edge-cases.md): what they should see, and how.

If installed: [starting a bot](../using-aiogram/references/core-guide.md),
[keyboards](../aiogram-keyboards/SKILL.md), [callback data](../aiogram-callback-data/SKILL.md),
[FSM](../aiogram-fsm/SKILL.md), [files](../aiogram-files/SKILL.md) and
[your own tests](../aiogram-testing/SKILL.md).

## Walk it before you hand it over

From the bot's folder, with its Python (path relative to this file):

```sh
python tools/walk-bot.py app.main:make_dispatcher
```

Offline and on a copy of the project, it opens every kind of screen it can reach, taps twice,
goes back, sends /help and a sticker mid-form, returns to old messages, presses the buttons
sent to the owner, restarts the bot and prints a map. Read the map as that person: is anything
unclear, missing or extra? Fix every FAIL and decide each LOOK, but don't spoil a good screen
to silence a line that is wrong about it. Pass valid answers with `--type` and deep links with
`--open "/start code"`; add `--group` if the bot can be added to groups and `--user ID` to walk
as its owner. It doesn't cover payments, inline mode or albums. The map quotes the bot, so use
test data if its database holds real people's records. Skip the walk for a single command.

Then tell the owner in everyday words what the bot does, how to start it and what they still
have to decide.

## Never

- “Welcome to…” with a feature list, “Choose an option:”, “Invalid input”, emoji on every button.
- A menu for one function; an admin panel, language choice, Docker or Redis nobody asked for.
- Success before saving, invented percentages, a traceback, “Something went wrong” and nothing else.
- “This button is outdated, press /start” where the bot can open that screen itself.
