from urllib.parse import urlsplit

from pyrogram.types import InlineKeyboardButton, InlineKeyboardMarkup, WebAppInfo
from pyrogram.enums import ButtonStyle

from ...core.config_manager import Config

URL_SCHEMES = ("http://", "https://", "tg://")


def _btn_style(style=None):
    return style or ButtonStyle.DEFAULT


def valid_url(link):
    text = str(link or "").strip()
    if not text.lower().startswith(URL_SCHEMES):
        return ""
    rest = text.split("://", 1)[1]
    if not rest or rest.startswith(("/", "?", "#")):
        return ""
    if any(ch.isspace() for ch in text):
        return ""
    return text


AD_BUTTON_KEYS = ("AD_BUTTON_1", "AD_BUTTON_2")


def parse_ad_button(value):
    if not isinstance(value, str):
        return None
    label, _, url = value.partition("|")
    label, url = label.strip(), valid_url(url)
    try:
        parts = urlsplit(url)
        if (
            label
            and parts.scheme in ("http", "https")
            and parts.hostname
            and parts.username is None
            and (parts.port is None or parts.port > 0)
            and not any(ord(char) < 32 for char in url)
        ):
            return label, url
    except ValueError:
        pass
    return None


class ButtonMaker:
    def __init__(self):
        self.buttons = {
            "default": [],
            "header": [],
            "f_body": [],
            "l_body": [],
            "footer": [],
        }

    def url_button(self, key, link, position=None, style=None):
        safe = valid_url(link)
        if not safe:
            from ... import LOGGER

            LOGGER.warning(f"dropping button {key!r} with unusable url {link!r}")
            return
        self.buttons[position if position in self.buttons else "default"].append(
            InlineKeyboardButton(text=key, url=safe, style=_btn_style(style))
        )

    def web_app_button(self, key, link, position=None, style=None):
        self.buttons[position if position in self.buttons else "default"].append(
            InlineKeyboardButton(
                text=key, web_app=WebAppInfo(url=link), style=_btn_style(style)
            )
        )

    def data_button(self, key, data, position=None, style=None):
        self.buttons[position if position in self.buttons else "default"].append(
            InlineKeyboardButton(text=key, callback_data=data, style=_btn_style(style))
        )

    def add_ad_buttons(self):
        added = False
        for key in AD_BUTTON_KEYS:
            if ad := parse_ad_button(getattr(Config, key)):
                self.url_button(*ad, position="l_body")
                added = True
        return added

    def build_menu(self, b_cols=1, h_cols=8, fb_cols=2, lb_cols=2, f_cols=8):
        def chunk(lst, n):
            return [lst[i : i + n] for i in range(0, len(lst), n)]

        menu = chunk(self.buttons["default"], b_cols)
        menu = (
            chunk(self.buttons["header"], h_cols) if self.buttons["header"] else []
        ) + menu
        for key, cols in (("f_body", fb_cols), ("l_body", lb_cols), ("footer", f_cols)):
            if self.buttons[key]:
                menu += chunk(self.buttons[key], cols)
        return InlineKeyboardMarkup(menu)

    def reset(self):
        for key in self.buttons:
            self.buttons[key].clear()
