# When Telegram, not the Python signature, decides

Use the relevant method and object in the [Bot API](https://core.telegram.org/bots/api).
These are cloud Bot API 10.5 rules, not guarantees about an older or local server.

## Units that are easy to mix up

| Field | Limit or unit | Check |
|---|---|---|
| [Message text](https://core.telegram.org/bots/api#sendmessage) | 1–4096 characters after parsing | Split formatted content without breaking entities. |
| [Photo caption](https://core.telegram.org/bots/api#sendphoto) | 0–1024 characters after parsing | Move overflow into a separate message. |
| [MessageEntity](https://core.telegram.org/bots/api#messageentity) | UTF-16 code units | Recalculate offsets after any text change. |
| [Button data](https://core.telegram.org/bots/api#inlinekeyboardbutton) | 1–64 bytes | Measure the complete UTF-8 payload. |
| [Callback answer](https://core.telegram.org/bots/api#answercallbackquery) | 0–200 characters | Acknowledge promptly; put long content in a message. |
| [Album](https://core.telegram.org/bots/api#sendmediagroup) | 2–10 items | No keyboard on the group itself. |
| [File download](https://core.telegram.org/bots/api#getfile) | Up to 20 MB; link valid at least one hour | Refresh with `getFile`. Never log the token-bearing URL. |

## “The handler works privately, not in the group”

- Inspect [privacy mode](https://core.telegram.org/bots/faq#what-messages-will-my-bot-get)
  and the bot's actual rights. Use a command filter for `/help@botname` rather than
  comparing raw text.
- Check [the update type](https://core.telegram.org/bots/api#update):
  `my_chat_member` concerns the bot itself. `chat_member`, `message_reaction` and
  `message_reaction_count` require admin status and explicit subscription.
  Omitting `allowed_updates` at the Bot API can retain the previous list; `[]`
  requests the default set, which excludes those three.
- Keep `message_thread_id` for forum topics, `direct_messages_topic_id` for channel
  direct messages and `business_connection_id` when acting for a business. Verify which
  ones the shortcut already supplies. Never derive the destination from a sender ID.
- The user behind a message may be absent or represented by `sender_chat`. Check the
  actor, target and current permission, not a display name or visible button.

## “It sent, but I can't edit or delete it”

- For [ordinary edits](https://core.telegram.org/bots/api#updating-messages), retain
  the target pair `chat_id` and `message_id`, or use `inline_message_id`. An inline
  edit may return `True`. Don't pass a reply keyboard to an edit.
- A media caption is not text. [Media edits](https://core.telegram.org/bots/api#editmessagemedia)
  can add media to text, including rich messages on supported versions. Inline media
  edits cannot upload a new file. Album type restrictions still apply.
- The 48-hour business edit rule applies to messages not sent by the bot and without
  an inline keyboard. It is **not** a general edit limit.
- [Deletion](https://core.telegram.org/bots/api#deletemessage) normally requires age
  under 48 hours. Private-chat dice must also be over 24 hours old. Check message type
  and role; even admin rights don't override all restrictions. A rejected edit is not
  a reason to delete history.

For a callback, `message` can be absent or inaccessible. With Bot API 10.5,
[callback query mode](https://core.telegram.org/bots/api#setmysettings) can request
inline IDs even for bot-sent messages. Check the actual [query](https://core.telegram.org/bots/api#callbackquery).
