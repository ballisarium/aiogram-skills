# What people do next

Use it as a checklist for the screens you have, not as a list of features to add.

| What happens | What they should see | How |
|---|---|---|
| Two quick taps, or the update arrives twice | The same screen or the same receipt | Save under the operation's ID with a unique constraint. A check before an `await` is not enough: the other tap passes it in the meantime. Ignore only “message is not modified”. |
| A message and a tap sent together in a form | They are handled in turn | `Dispatcher(events_isolation=SimpleEventIsolation())`, with memory storage too. |
| The request only goes to a chat, nothing is stored | “Sent” on the second tap too, not “expired” | When you clear the form, keep the ID of the one that was sent. |
| The work is done but the reply failed | The receipt after the next tap or /start | Save, then close the draft at once. Its old buttons look the record up by its ID. |
| A new booking, order or application | The owner learns about it once | Tell them only when a new record was saved. A failed message to them must not break the receipt. |
| The owner accepts, refuses or finishes it | A message, and the new status in their list | Buttons under the owner's notification. Check the owner's ID on the tap, save, then tell the person. |
| Tap on last week's message | The current screen, or what has changed | Address in the button, current data on the screen, one last handler for unknown buttons. |
| The message is deleted or too old to edit | A new message with the same screen | The edit fails with “message to edit not found” or “message can't be edited”, or `query.message` is an `InaccessibleMessage`, which has `answer` but no `edit_text`. |
| Refresh, and nothing has changed | “Nothing new yet” | Edit first, then answer the tap: “message is not modified” means there is no news. |
| Tap that waited while the bot was down | The action still happens | Answering it fails with “query is too old”. Suppress that error, not the action. |
| An item from the list is gone | “No longer available” and the list | Look it up by ID on every tap. Never index the list. |
| The last item of the last page is removed | The previous page, or an empty state with an action | Clamp the page after counting again. |
| A card opened from favourites, search or a link | Back to that place | Carry the source in the button. |
| A sticker, photo or voice instead of text | The same question and what to send | A last handler for the form's states without a content filter. |
| /help in the middle of a form | Help and the same question | Don't change the state. |
| /start or another section in the middle of a form | The main menu with “Continue” | `set_state(None)` keeps the answers; `clear()` drops them. |
| A comma, spaces or +49 in a number | It is accepted | Normalise first, then validate. Quote the format in the error. |
| An album instead of one file | One answer for photos of one thing, or one for each file if every file is its own job | Items share `media_group_id` and arrive as separate messages. |
| Back or Stop during [slow work](jobs.md) | The screen they chose stays | Forget the job when the screen changes, and check it before drawing the result. |
| Two people press in one group | “This menu belongs to Anna”, or an answer only they see | Everybody sees the same message. Keep its owner's ID in the button and compare it with `query.from_user.id`, or put personal data in `query.answer()`. |
| An admin button in the wrong hands | A short refusal | Check the right on the tap, not when the menu is drawn. |
| The bot is used in topics | A reply in the same topic | `Message.answer` keeps the topic, an `InaccessibleMessage` doesn't know it. By default a person has one form in the whole chat; `Dispatcher(fsm_strategy=FSMStrategy.USER_IN_TOPIC)` gives each topic its own. |
| A reminder or notification | What it is about and a button to act | The button opens a normal screen; its Back leads to the main menu. |
| The person blocked the bot | Nothing, and no retries | `TelegramForbiddenError`: mark the chat as inactive until the next /start. |
| Nothing found, nothing saved yet | Why it is empty and the first step | “No visits yet” with [Book a visit], not a blank list. |

## Which surface to use

| Need | Use |
|---|---|
| Move between screens | Inline buttons, edit the same message |
| Receipt, document, notification | A new message, so it stays in the history |
| Confirm a small thing on the same screen | The text of `query.answer()`, up to 200 characters |
| Something they must read | The message itself: a toast disappears |
| Free text, number, date | A question with an example; buttons for the usual answers |
| Phone or location | A reply button with `request_contact` or `request_location`, private chats only |
| A few sections used daily | A reply keyboard, plus the same commands in /help |

[Callback queries](https://core.telegram.org/bots/api#callbackquery) ·
[Updating messages](https://core.telegram.org/bots/api#updating-messages) ·
[Commands every bot should have](https://core.telegram.org/bots/features#global-commands)
