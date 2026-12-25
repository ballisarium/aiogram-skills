---
name: aiogram-scenes
description: >
  Use when working with aiogram 3 Scene, SceneRegistry, ScenesManager or SceneWizard:
  entry hooks, history, back, retake and exit. For ordinary StatesGroup conversations
  use aiogram-fsm.
metadata:
  aiogram: "3.34.0"
  bot_api: "10.5"
  stability: "experimental"
  python: ">=3.11,<3.16"
  source: https://github.com/aiogram/aiogram
  documentation: https://docs.aiogram.dev/en/v3.34.0/dispatcher/finite_state_machine/scene.html
  verified: "2026-12-18"
---

# Debug a scene transition

The Scenes API is experimental. Check the project's installed `aiogram.fsm.scene`
instead of introducing it for an ordinary form. If installed,
[bot logic](../aiogram-bot-logic/SKILL.md) has one without scenes. Record the triggering
event, active state, stored data and history before and after each transition.

## Enter through the right route

- Register each scene with `SceneRegistry(router).add(...)`. Its middleware supplies
  `scenes: ScenesManager` in that subtree when an FSM context exists.
- Enter via `router.message.register(Step.as_handler(), Command("go"))` or
  `await scenes.enter(Step)`. Apply permission checks on the entry handler.
  Filters on `@on.message.enter(...)` are **not** an access check.
- Entry hooks depend on the event. A callback needs `@on.callback_query.enter()`,
  not just `@on.message.enter()`. Answer the query and reject stale or inaccessible
  targets before changing state.
- A broad scene handler can swallow commands. Put exits where they win routing.
  Scene handlers follow declaration order by default since [3.19](https://docs.aiogram.dev/en/v3.34.0/changelog.html);
  check older releases and custom resolvers.
  `callback_query_without_state=True` bypasses the scene state filter for callbacks.

## Navigation isn't cleanup

| Action | Check |
|---|---|
| `wizard.goto(Other)` | Is the destination registered, and does its entry hook handle this event? |
| `wizard.back()` | History restores saved state **and data**; later edits may disappear. Test empty history separately. |
| `wizard.retake()` | Re-entry can erase answers with `reset_data_on_enter=True`. For a validation error, repeating the prompt may suffice. |
| `wizard.exit()` or `scenes.close()` | Exiting an active scene clears its history, not necessarily its data. Clear owned answers explicitly if needed. |

Scene history uses a separate destiny. With Redis and `DefaultKeyBuilder`, check
`with_destiny=True` before relying on back navigation. Don't silently change
existing storage keys.

[Two-step wizard and offline checks](references/examples.md) ·
[Scenes](https://docs.aiogram.dev/en/v3.34.0/dispatcher/finite_state_machine/scene.html) ·
[Implementation](https://github.com/aiogram/aiogram/blob/v3.34.0/aiogram/fsm/scene.py)
