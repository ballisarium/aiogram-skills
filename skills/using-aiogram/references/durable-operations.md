# Recovery for work that outlives a handler

Use this only when the application already has background work or needs restart,
cancellation or duplicate-delivery guarantees. These are application choices, not
services provided by aiogram.

## What can be repeated?

| Last known outcome | Next action |
|---|---|
| Definitely rejected before any effect | Retry only a transient rejection, respecting its deadline and a bounded budget. |
| Telegram returned success | Record the result and resume **after** that step. A failed status edit or analytics write doesn't undo delivery. |
| Request may have reached Telegram but the reply was lost | Reconcile against trustworthy evidence or surface an unresolved result. Blind replay can duplicate the action. |

A unique update ID can prevent duplicate **intake**, not repeated external effects.
If recovery matters, record intent before a mutation and its result immediately after.
A crash in between remains ambiguous. Don't promise exactly-once sending without a
mechanism to prove it. A matching title or item count alone doesn't prove ownership.

## Keep ownership explicit

- Bind the action to the bot, authorised actor, destination, source revision and
  operation ID. Recheck after waits. Claim work atomically; check the current claim
  when saving progress, rescheduling, finishing or releasing resources.
- For ordered batches, keep the original item order and the returned message IDs
  for each confirmed part. A failed follow-up or partial response must not replay the
  whole batch. Acknowledge results separately from cosmetic updates.
- Arbitrate cancellation and permission to send in the same state transition.
  If cancellation won, no later worker may publish. If sending started, don't claim
  it was stopped. Cancelling an await doesn't recall a network request or stop a
  running thread.
- Stop intake first on shutdown. Drain or checkpoint owned tasks before closing
  clients. Settle resources once, including for work cancelled before it started.
  Never release a successor's claim or remove files still needed for recovery.

## Reproduce the race

Pause the fake sender immediately before and after acceptance. Try a duplicate tap,
restart or cancellation there. Assert the exact request count, stored result and
next legal action. Keep private payloads out of logs.

[aiogram response handling](https://github.com/aiogram/aiogram/blob/v3.34.0/aiogram/client/session/base.py) ·
[Telegram response parameters](https://core.telegram.org/bots/api#responseparameters) ·
[Python cancellation](https://docs.python.org/3/library/concurrent.futures.html#concurrent.futures.Future.cancel)
