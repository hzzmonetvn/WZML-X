from asyncio import Event, TimeoutError, wait_for

from .... import LOGGER
from ...telegram_helper.button_build import ButtonMaker
from ...telegram_helper.message_utils import send_message

DEST_WAIT_SECONDS = 180

# callback value -> label
ENGINE_DESTS = {
    "leech": "Leech to Telegram",
}
UPHOSTER_DESTS = {
    "gofile": "GoFile",
    "pixeldrain": "PixelDrain",
    "telecloud": "Telecloud",
    "buzzheavier": "BuzzHeavier",
    "filecloud24": "FileCloud24",
}


def pending_dest(listener):
    return getattr(listener, "_dest_wait", None)


def _menu(listener):
    buttons = ButtonMaker()
    for value, label in ENGINE_DESTS.items():
        buttons.data_button(label, f"dsel {listener.mid} {value}")
    for value, label in UPHOSTER_DESTS.items():
        buttons.data_button(label, f"dsel {listener.mid} uh:{value}")
    buttons.data_button("Cancel", f"dsel {listener.mid} cancel")
    return buttons.build_menu(b_cols=2)


async def ask_destination(listener):
    """Let the user pick a destination. Returns (kind, value) or None to cancel.

    kind is "leech", "uphoster" or "dest" (a literal upload destination).
    """
    listener._dest_wait = Event()
    listener._dest_choice = None
    message = await send_message(
        listener.message,
        "<b>Where should this upload go?</b>\n"
        f"<i>No choice within {DEST_WAIT_SECONDS}s keeps the current default.</i>",
        _menu(listener),
    )
    if message is None:
        listener._dest_wait = None
        return None
    try:
        await wait_for(listener._dest_wait.wait(), DEST_WAIT_SECONDS)
    except TimeoutError:
        LOGGER.info("destination picker timed out, keeping default")
    finally:
        listener._dest_wait = None
    return listener._dest_choice


def apply_dest_choice(listener, value):
    if getattr(listener, "_dest_wait", None) is None:
        return False
    if value == "cancel":
        listener._dest_choice = None
    elif value == "leech":
        listener._dest_choice = ("leech", "")
    elif value.startswith("uh:"):
        listener._dest_choice = ("uphoster", value[3:])
    else:
        listener._dest_choice = ("dest", value)
    listener._dest_wait.set()
    return True
