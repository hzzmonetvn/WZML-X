from asyncio import Event, TimeoutError, wait_for
from urllib.parse import parse_qs, urlencode, urlparse, urlunparse

from aiohttp import ClientSession

from .... import LOGGER, task_dict, task_dict_lock
from ...ext_utils.bot_utils import new_task
from ...ext_utils.sourceforge_mirrors import is_sourceforge, rank_mirrors
from ...telegram_helper.button_build import ButtonMaker
from ...telegram_helper.message_utils import send_message

MIRROR_WAIT_SECONDS = 120
MIRROR_BUTTONS = 6


def pending_mirror(user_id):
    with task_dict_lock:
        for task in task_dict.values():
            listener = getattr(task, "listener", None)
            if (
                listener is not None
                and listener.user_id == user_id
                and getattr(listener, "_sf_wait", None) is not None
            ):
                return listener
    return None


def with_mirror(url, mirror):
    parsed = urlparse(url)
    query = parse_qs(parsed.query)
    query["use_mirror"] = [mirror]
    return urlunparse(parsed._replace(query=urlencode(query, doseq=True)))


def _menu(listener, ranked):
    buttons = ButtonMaker()
    for mirror, latency in ranked[:MIRROR_BUTTONS]:
        buttons.data_button(
            f"{mirror} ({latency / 1000:.1f}s)", f"sfm {listener.mid} {mirror}"
        )
    buttons.data_button("Auto (fastest)", f"sfm {listener.mid} auto")
    buttons.data_button("Cancel", f"sfm {listener.mid} cancel")
    return buttons.build_menu(b_cols=2)


@new_task
async def ask_mirror(listener, url):
    """Ask the user to pick a SourceForge mirror before the download starts."""
    try:
        async with ClientSession() as session:
            ranked = await rank_mirrors(session, url)
    except Exception as err:
        LOGGER.info(f"SourceForge mirror ranking failed: {err}")
        return None
    if not ranked:
        return None

    listener._sf_wait = Event()
    listener._sf_choice = ranked[0][0]
    message = await send_message(
        listener.message,
        f"<b>SourceForge mirrors for</b> <code>{listener.name or url}</code>\n"
        f"<i>Fastest measured first. Auto starts in {MIRROR_WAIT_SECONDS}s.</i>",
        _menu(listener, ranked),
    )
    if message is None:
        listener._sf_wait = None
        return ranked[0][0]
    listener._sf_msg = message
    try:
        await wait_for(listener._sf_wait.wait(), MIRROR_WAIT_SECONDS)
    except TimeoutError:
        pass
    finally:
        listener._sf_wait = None
    return listener._sf_choice


def apply_choice(listener, choice):
    if listener._sf_wait is not None:
        listener._sf_choice = choice
        listener._sf_wait.set()
        return True
    return False
