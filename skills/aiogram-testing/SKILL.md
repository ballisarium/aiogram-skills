---
name: aiogram-testing
description: >
  Use when testing or reproducing aiogram 3 bot behaviour offline: pytest, aiogram.test,
  Dispatcher.feed_update, fake Bot API sessions, handler selection, callback clicks and FSM
  assertions. Not a live Telegram smoke test.
metadata:
  aiogram: "3.34.0"
  bot_api: "10.5"
  python: ">=3.11,<3.16"
  source: https://github.com/aiogram/aiogram
  documentation: https://docs.aiogram.dev/en/v3.34.0/dispatcher/testing.html
  verified: "2026-12-18"
---

# Test the boundary that can fail

Read the project's test setup and installed version. A direct handler call can check a
calculation, but it skips router order, filters, middleware injection and state lookup.
For those, drive a full update through the actual dispatcher.

## Choose one harness

- **aiogram 3.33+** ships experimental `aiogram.test`. If available, use the project's
  async pytest runner with `bot_dispatcher`, `bot_user`, `bot_chat` and `bot_env`.
  Check the installed fixture signatures: this API can change across minors.
  [Example: send a command and click the returned button](references/aiogram-test.md).
- **Earlier releases or custom sessions:** use a `Bot` with a recording `BaseSession`
  and `await dp.feed_update(bot, update)`. Supply real aiogram models and explicit
  results. A fake token alone doesn't stop network requests.
  [Portable example](references/recording-session.md).

To meet the finished bot the way a person does, with double taps, Back and old messages, run
the offline walk from [bot logic](../aiogram-bot-logic/SKILL.md), if installed. It finds dead
ends; the tests here pin exact behaviour.

## Make a false positive difficult

- Build fresh routers per dispatcher. One that a module keeps can be attached only once,
  so import that module anew for each test. Preserve registration order and production
  defaults. Replace external services and storage at their injection points.
- Assert **which** handler ran, exact outgoing method, target, fields, count and
  resulting state. For a callback, click the button the bot actually produced.
  Use a positive timestamp for the original message: `date=0` denotes an
  inaccessible one. Check an invalid or repeated action has no unintended effect.
- Inject a realistic API rejection or lost response at the call boundary. Use events
  to control races, not wall-clock sleeps. Close resources you created.

A fake may synthesise results for unsupported methods. Offline tests don't establish
live permissions, formatting acceptance, webhook delivery or client rendering.

[Testing toolkit](https://docs.aiogram.dev/en/v3.34.0/dispatcher/testing.html) ·
[Dispatcher](https://docs.aiogram.dev/en/v3.34.0/dispatcher/dispatcher.html)
