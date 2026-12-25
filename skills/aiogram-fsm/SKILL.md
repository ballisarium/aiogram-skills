---
name: aiogram-fsm
description: >
  Use when building aiogram 3 multi-step forms, /cancel or back navigation, or when
  answers disappear, leak between users or race. Covers FSMContext, StatesGroup,
  storage and isolation. For SceneWizard use aiogram-scenes.
metadata:
  aiogram: "3.34.0"
  bot_api: "10.5"
  python: ">=3.11,<3.16"
  source: https://github.com/aiogram/aiogram
  documentation: https://docs.aiogram.dev/en/v3.34.0/dispatcher/finite_state_machine/index.html
  verified: "2026-12-18"
---

# Follow one conversation key

Map entry, valid input, invalid input, cancellation and completion. Decide which
data each transition keeps. Don't add a state machine to a stateless command or a menu.
For what Back, /start and a correction should do to a form, see
[bot logic](../aiogram-bot-logic/SKILL.md), if installed.

## Transitions

- Inject `state: FSMContext` by name. Use `StateFilter(None)` for idle-only entry; it
  also passes for updates without a state context. No state filter matches **every**
  state. Place exits before broad text handlers.
  Guard each step by state and input type. Invalid input should keep the right step.
- `await state.update_data(...)` merges data. `await state.set_state(...)` changes
  only the state; even `set_state(None)` keeps answers. `await state.clear()` removes
  both. Clear only the flow's own data. Going back may invalidate later answers.
- Stored states are strings. Renaming a `StatesGroup` or state can strand existing
  users. Recover only demonstrably retired states; don't clear unfamiliar flows.

## Lost state or double processing

Check `FSMStrategy`, storage and key construction **together**. The default
`USER_IN_CHAT` separates users within chats, not topics. Inspect bot, thread,
business and sender-chat identity when relevant. Some updates (e.g. a poll) have
no state context. `dp.fsm.get_context(...)` is synchronous and expects the actual
key IDs; it doesn't apply the strategy for you.

`MemoryStorage` loses state on restart. Use persistent storage if a conversation
must resume, shared storage for replicas. Persistence alone doesn't serialise concurrent
updates. If order matters, inspect `events_isolation`: `SimpleEventIsolation` is
local; shared storage needs coordinated locking. Don't hold a lock during slow work.

Run the flow with two users, invalid input, cancellation and a quick double submit.
Check state **and** data after each transition.

[Complete form, recovery and Redis examples](references/examples.md) ·
[FSM](https://docs.aiogram.dev/en/v3.34.0/dispatcher/finite_state_machine/index.html) ·
[Storage](https://docs.aiogram.dev/en/v3.34.0/dispatcher/finite_state_machine/storages.html) ·
[Strategy](https://docs.aiogram.dev/en/v3.34.0/dispatcher/finite_state_machine/strategy.html)
