# Files and slow work

Take a file, say that it is being worked on, let the person stop it, then send the result or
the reason. `clean` is demo work: put yours there. The same shape fits a report, a conversion
or any request that takes longer than a couple of seconds.

## What to keep when you adapt it

- **The status is edited, the result is a new message.** The status is true at every moment:
  working, ready, stopped, or failed and why. The result stays in the history.
- **Stop works until the result is being sent.** A later tap is told that it is on its way.
- **No invented progress.** Show real stages, “Page 3 of 10”, or just “Working on…”.
- **A late result has no right to the screen.** Here Stop takes the job away. If the work
  starts from a menu, key `jobs` by the menu message and drop the entry whenever that message
  shows another screen. Draw the result only while `jobs.get(place) is job`.
- **A thread cannot be stopped.** Its result is dropped, but `clean` runs to the end. Give heavy
  work a process you can terminate.
- **Several files are several jobs.** An album also arrives as separate messages. Each file gets
  its own status, Stop and answer.
- **Nothing touches the disk.** The file stays in memory, and the sender's filename is only a
  label. If the work needs files on disk, let `clean` create its own temporary folder and
  remove it: the thread is still running after Stop.
- **Event isolation holds its lock until the handler ends.** If the bot uses it, run the rest of
  `take` as a background task. Otherwise Stop waits for the work it should stop.
- **A restart loses the work.** The status keeps its button to the end, and after a restart that
  button asks for the file again. If losing the work hurts, save the job and finish it after the
  start.

## The bot

```python
import asyncio
import logging
import secrets
from contextlib import suppress
from io import BytesIO

from aiogram import Bot, F, Router
from aiogram.exceptions import TelegramAPIError
from aiogram.types import (
    BufferedInputFile,
    CallbackQuery,
    Document,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    Message,
)

router = Router()
router.message.filter(F.chat.type == "private")  # the last handler answers everything
TYPES, LIMIT = (".txt", ".csv"), 5_000_000
ASK = "Send me a .txt or .csv file up to 5 MB. I will return it without empty lines."
OVER = "This work is over. If you have no result, send the file again."
RUN = f"stop:{secrets.token_hex(4)}"  # a button with another one was left before a restart
STOP = InlineKeyboardMarkup(
    inline_keyboard=[[InlineKeyboardButton(text="Stop", callback_data=RUN)]]
)
jobs: dict[tuple[int, int], asyncio.Task[bytes]] = {}  # the work behind each status message


class BadFile(Exception):
    """The file is at fault. The person sees this text."""


def clean(source: bytes) -> bytes:
    """The work itself, here a demo. It runs in a thread, so nobody else has to wait."""
    try:
        lines = [line for line in source.decode().splitlines() if line.strip()]
    except UnicodeDecodeError:
        raise BadFile("It is not UTF-8 text. Save it as UTF-8 and send it again.") from None
    if not lines:
        raise BadFile("There is nothing in it but empty lines.")
    return "\n".join(lines).encode()


async def work(bot: Bot, document: Document) -> bytes:
    source = BytesIO()
    await bot.download(document, destination=source)
    return await asyncio.to_thread(clean, source.getvalue())


async def report(status: Message, text: str) -> None:
    with suppress(TelegramAPIError):  # they may have deleted the status
        await status.edit_text(text, parse_mode=None)


@router.message(F.document.as_("document"))
async def take(message: Message, document: Document, bot: Bot) -> None:
    name = document.file_name or "file"
    if not name.lower().endswith(TYPES) or (document.file_size or 0) > LIMIT:
        await message.answer(f"I can't take “{name}”. {ASK}", parse_mode=None)
        return
    status = await message.answer(f"Working on “{name}”…", reply_markup=STOP, parse_mode=None)
    place = status.chat.id, status.message_id
    jobs[place] = job = asyncio.create_task(work(bot, document))
    try:
        await asyncio.wait([job])
        if job.cancelled():
            text = f"Stopped, nothing was done with “{name}”."
        else:
            await message.answer_document(BufferedInputFile(job.result(), filename=name))
            text = f"“{name}” is ready."
    except BadFile as error:
        text = f"I can't use “{name}”. {error}"
    except Exception:  # whatever it was, the status must not say “working” for ever
        logging.exception("cannot process a file")
        text = f"“{name}” could not be processed. Try again a little later."
    finally:
        jobs.pop(place).cancel()  # if the bot is being stopped, the work ends with it
    await report(status, text)


@router.callback_query(F.data.startswith("stop:"))
async def stop(query: CallbackQuery) -> None:
    status = query.message
    job = jobs.get((status.chat.id, status.message_id)) if status else None
    if job is None:
        note = OVER
    else:
        note = "" if job.cancel() else "It is done already, the result is on its way."
    with suppress(TelegramAPIError):  # the tap is too old to answer, but not to act on
        await query.answer(note)
    if job is None and isinstance(status, Message) and query.data != RUN:
        await report(status, OVER)  # it may still say “working”


@router.message()  # /start, /help, a photo, a question: keep this handler last
async def explain(message: Message) -> None:
    await message.answer(ASK)
```

A bot can download up to 20 MB. It can send photos up to 10 MB and other files up to 50 MB.

[Downloads](https://core.telegram.org/bots/api#getfile) ·
[Sending files](https://core.telegram.org/bots/api#sending-files) ·
[Running in threads](https://docs.python.org/3/library/asyncio-task.html#running-in-threads)
