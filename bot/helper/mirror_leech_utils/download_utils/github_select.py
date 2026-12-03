from asyncio import get_running_loop, wait_for
from secrets import token_hex

from pyrogram.types import Message

from ...telegram_helper.button_build import ButtonMaker
from ...telegram_helper.message_utils import delete_message, send_message

GITHUB_PROXIES = (
    "https://gh-proxy.com",
    "https://gh-proxy.org",
    "https://cdn.gh-proxy.org",
    "https://edgeone.gh-proxy.org",
    "https://hk.gh-proxy.org",
    "https://ghfast.top",
    "https://ghfile.geekertao.top",
    "https://gh.chjina.com",
    "https://gh.monlor.com",
    "https://gh.jasonzeng.dev",
    "https://ghproxy.monkeyray.net",
    "https://github.ednovas.xyz",
    "https://gh.nxnow.top",
    "https://ghproxy.cxkpro.top",
    "https://fastgit.cc",
    "https://gh.zwy.one",
    "https://gitproxy.mrhjx.cn",
    "https://github.boki.moe",
    "https://gh.xxooo.cf",
    "https://gh.llkk.cc",
    "https://wget.la",
)
GITHUB_WAIT_SECONDS = 60
_pending = {}


async def pick_github_url(listener, url):
    token = token_hex(8)
    buttons = ButtonMaker()
    buttons.data_button("GitHub Direct", f"ghpick {token} 0", position="header")
    for index, proxy in enumerate(GITHUB_PROXIES, 1):
        buttons.data_button(proxy.removeprefix("https://"), f"ghpick {token} {index}")
    choice = get_running_loop().create_future()
    _pending[token] = (listener.user_id, listener.message.chat.id, choice)
    prompt = None
    try:
        prompt = await send_message(
            listener.message,
            "<b>Choose a GitHub download server</b>\n"
            "Proxies are third-party services. "
            f"GitHub Direct is used if you do not choose within {GITHUB_WAIT_SECONDS}s.",
            buttons.build_menu(2),
            block=False,
        )
        if not isinstance(prompt, Message):
            return url
        try:
            index = await wait_for(choice, GITHUB_WAIT_SECONDS)
        except TimeoutError:
            return url
        return f"{GITHUB_PROXIES[index - 1]}/{url}" if index else url
    finally:
        _pending.pop(token, None)
        choice.cancel()
        await delete_message(prompt)


async def github_proxy_choice(_, query):
    fields = query.data.split()
    if len(fields) != 3 or fields[1] not in _pending:
        await query.answer("This selection has expired.")
        return
    user_id, chat_id, choice = _pending[fields[1]]
    if (
        query.from_user.id != user_id
        or not query.message
        or query.message.chat.id != chat_id
    ):
        await query.answer("This selection is not for you.", show_alert=True)
        return
    if not fields[2].isascii() or not fields[2].isdigit():
        await query.answer("Invalid server.")
        return
    index = int(fields[2])
    if not 0 <= index <= len(GITHUB_PROXIES) or choice.done():
        await query.answer("This selection is no longer available.")
        return
    choice.set_result(index)
    await query.answer()
