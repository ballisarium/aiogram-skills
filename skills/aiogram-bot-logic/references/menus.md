# Menus and lists with a way back

A small tea shop: main menu, sections, pages, cards, a second list that shows the same cards,
and links that open one card. There is no FSM and no database. The button carries the whole
address of the screen, so two open menus never disturb each other and a restart changes
nothing. Put real data behind `teas_in` and `draw`; the rest can stay.

## What to keep when you adapt it

- **Return address.** `to` says which list the card was opened from. Add filters and sorting
  the same way, as short codes. A card opened by a link has no previous screen: Back leads to
  its place in the catalogue.
- **Items by ID, never by position.** Lists change while a menu is open. Sort by something
  stable, clamp the page and re-check the item on every tap. After a deletion show the same
  page, or the last one that still exists.
- **64 bytes.** A search phrase does not fit into a button. Save the query with its filters
  under a short random ID and send the ID and page. If the query is gone, say so and offer a
  new search.
- **Deployed buttons.** Adding a field to `Go`, even with a default, breaks every button
  already sent: `unpack` counts the parts. Change the prefix, and let the last handler open
  the current menu. Include its router after all the others.
- **Add and Remove, not Toggle.** Put the wanted result in the button (`fav:add:7`). The
  second tap then changes nothing. Draw the mark from saved data, not from the button.
- **Back is one step.** A fixed tree needs no history. If a card opens another card, keep a
  short trail per message, drop the oldest entries and clear it in the main menu.

## The bot

```python
from contextlib import suppress
from math import ceil

from aiogram import F, Router
from aiogram.exceptions import TelegramBadRequest
from aiogram.filters import CommandObject, CommandStart
from aiogram.filters.callback_data import CallbackData
from aiogram.types import CallbackQuery, InlineKeyboardButton, InlineKeyboardMarkup, Message

router = Router()
Screen = tuple[str, InlineKeyboardMarkup]
PAGE_SIZE = 3
SECTIONS = {"green": "Green tea", "black": "Black tea", "herbal": "Herbal tea"}
TEAS = {  # demo data: section, name, description
    1: ("green", "Sencha", "Fresh and grassy."),
    2: ("green", "Longjing", "Flat leaves, a nutty taste."),
    3: ("green", "Gunpowder", "Rolled leaves, strong."),
    4: ("green", "Genmaicha", "Sencha with roasted rice."),
    5: ("black", "Assam", "Malty, good with milk."),
    6: ("black", "Keemun", "Soft, a hint of cocoa."),
}


class Go(CallbackData, prefix="go"):
    """The address of a screen. The button carries all of it, so nothing is kept in memory."""

    to: str  # "home", "sections", "new" or a section
    page: int = 0
    tea: int = 0  # 0 opens the list, an ID opens a card above that list


def button(text: str, to: str, page: int = 0, tea: int = 0) -> InlineKeyboardButton:
    return InlineKeyboardButton(text=text, callback_data=Go(to=to, page=page, tea=tea).pack())


def teas_in(to: str) -> list[int]:
    if to == "new":
        return sorted(TEAS, reverse=True)[:2]
    return [tea for tea, (section, *_) in TEAS.items() if section == to]


def draw(go: Go) -> Screen:
    """Turn any address, even an outdated one, into a screen."""
    if go.to == "sections":
        text = "Which tea do you like?"
        rows = [[button(title, section)] for section, title in SECTIONS.items()]
        rows.append([button("Back", "home")])
    elif go.to != "new" and go.to not in SECTIONS:
        text = "Tea shop"
        rows = [[button("Catalogue", "sections")], [button("New teas", "new")]]
    elif go.tea in TEAS:
        _, name, description = TEAS[go.tea]
        text = f"{name}\n{description}"
        rows = [[button("Back", go.to, go.page), button("Menu", "home")]]
    else:
        text, teas = SECTIONS.get(go.to, "New teas"), teas_in(go.to)
        pages = max(1, ceil(len(teas) / PAGE_SIZE))
        page = min(max(go.page, 0), pages - 1)  # the list may have become shorter
        shown = teas[page * PAGE_SIZE : (page + 1) * PAGE_SIZE]
        rows = [[button(TEAS[tea][1], go.to, page, tea)] for tea in shown]
        turns = [("Previous", page - 1), ("Next", page + 1)]
        rows.append([button(label, go.to, n) for label, n in turns if 0 <= n < pages])
        rows.append([button("Back", "home" if go.to == "new" else "sections")])
        if not teas:
            text += "\nNothing here today. Try another section."
        elif pages > 1:
            text += f", page {page + 1} of {pages}"
    return text, InlineKeyboardMarkup(inline_keyboard=[row for row in rows if row])


async def show(target: Message | CallbackQuery, screen: Screen, note: str = "") -> None:
    """Answer the tap once and redraw its message. Send a new one if it cannot be edited."""
    text, keys = screen
    text = f"{note}\n\n{text}" if note else text
    message = target if isinstance(target, Message) else target.message
    if isinstance(target, CallbackQuery):
        with suppress(TelegramBadRequest):  # the tap is too old to answer, but not to act on
            await target.answer()
        if isinstance(message, Message):
            try:
                await message.edit_text(text, reply_markup=keys, parse_mode=None)
                return
            except TelegramBadRequest as error:
                if "not modified" in error.message:  # the second of two taps
                    return
    if message:  # no parse mode: a name or a title may contain "<"
        await message.answer(text, reply_markup=keys, parse_mode=None)


@router.message(CommandStart())
async def start(message: Message, command: CommandObject) -> None:
    """Open the shop, or one tea from a link such as t.me/<bot>?start=tea_4."""
    tea = (command.args or "").removeprefix("tea_")
    if tea.isdecimal() and int(tea) in TEAS:
        section = TEAS[int(tea)][0]
        page = teas_in(section).index(int(tea)) // PAGE_SIZE  # Back leads to its real place
        await show(message, draw(Go(to=section, page=page, tea=int(tea))))
    else:
        note = "This tea is no longer sold." if tea else ""
        await show(message, draw(Go(to="home")), note)


@router.callback_query(Go.filter())
async def move(query: CallbackQuery, callback_data: Go) -> None:
    gone = callback_data.tea and callback_data.tea not in TEAS
    await show(query, draw(callback_data), "This tea is no longer sold." if gone else "")


@router.message(F.chat.type == "private")  # keep the last two handlers last in the whole bot
async def anything_else(message: Message) -> None:
    await show(message, draw(Go(to="home")))


@router.callback_query()
async def retired_button(query: CallbackQuery) -> None:
    await show(query, draw(Go(to="home")), "The menu has changed since then.")
```

## Cards with photos

A text message can become a photo, but a photo cannot become text again: it has to be deleted
and replaced. For taps, use this instead of `show`. Pass the `file_id` of the first upload.

```python
from collections import deque
from contextlib import suppress

from aiogram.exceptions import TelegramBadRequest
from aiogram.types import CallbackQuery, InlineKeyboardMarkup, InputMediaPhoto, Message

replaced: deque[tuple[int, int]] = deque(maxlen=1000)  # photos with a newer message instead


async def show_card(
    query: CallbackQuery, text: str, keys: InlineKeyboardMarkup, photo: str = ""
) -> None:
    """Draw a screen, with a photo or without one, in place of the tapped message."""
    with suppress(TelegramBadRequest):
        await query.answer()
    old = query.message
    if isinstance(old, Message) and old.photo and not photo:  # a photo cannot become text
        place, gone = (old.chat.id, old.message_id), False
        if place in replaced:  # this is the second of two taps
            return
        replaced.append(place)
        try:
            await old.answer(text, reply_markup=keys, parse_mode=None)
            with suppress(TelegramBadRequest):  # somebody deleted it, or it is too old for that
                gone = await old.delete()
        finally:
            if not gone and place in replaced:  # the photo may still be there with its buttons
                replaced.remove(place)
        return
    if isinstance(old, Message):
        try:
            if photo:
                card = InputMediaPhoto(media=photo, caption=text, parse_mode=None)
                await old.edit_media(card, reply_markup=keys)
            else:
                await old.edit_text(text, reply_markup=keys, parse_mode=None)
            return
        except TelegramBadRequest as error:
            if "not modified" in error.message:
                return
    if old and photo:  # too old or deleted, so send a new message
        await old.answer_photo(photo, caption=text, reply_markup=keys, parse_mode=None)
    elif old:
        await old.answer(text, reply_markup=keys, parse_mode=None)
```

## A keyboard under the input field

A reply button sends its label as an ordinary message. Use it for a few sections people open
every day, or to ask for a phone number or location. Match its exact labels, in every
language, before the handlers that read typed text. Keep the inline Back inside a section:
both keyboards cannot be attached to one message.

[Button limits](https://core.telegram.org/bots/api#inlinekeyboardbutton) ·
[Editing media](https://core.telegram.org/bots/api#editmessagemedia) ·
[Deep links](https://core.telegram.org/bots/features#deep-linking)
