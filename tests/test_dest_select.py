import asyncio
import sys
import unittest
from pathlib import Path
from types import ModuleType, SimpleNamespace
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
SELECT = ROOT / "bot/helper/mirror_leech_utils/download_utils/dest_select.py"


class _Buttons:
    def __init__(self):
        self.items = []

    def data_button(self, text, data, **kw):
        self.items.append((text, data))

    def build_menu(self, **kw):
        return self.items


class DestSelectTest(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.sent = []
        aiohttp = ModuleType("aiohttp")
        aiohttp.ClientSession = object
        buttons = ModuleType("_d.buttons")
        buttons.ButtonMaker = _Buttons
        messages = ModuleType("_d.messages")
        messages.send_message = self._send
        stubs = {
            "_d": ModuleType("_d"),
            "_d.buttons": buttons,
            "_d.messages": messages,
        }
        mods = sys.modules.copy()
        mods.update(stubs)
        module = ModuleType("_d.sel")
        source = SELECT.read_text()
        source = source.replace(
            "from .... import LOGGER",
            "import logging\nLOGGER = logging.getLogger('t')",
        )
        source = source.replace(
            "from ...telegram_helper.button_build import ButtonMaker",
            "from _d.buttons import ButtonMaker",
        )
        source = source.replace(
            "from ...telegram_helper.message_utils import send_message",
            "from _d.messages import send_message",
        )
        with patch.dict(sys.modules, stubs):
            exec(compile(source, str(SELECT), "exec"), module.__dict__)
        self.sel = module

    async def _send(self, message, text, buttons=None, *a, **kw):
        self.sent.append((text, buttons))
        return SimpleNamespace(id=1)

    def listener(self):
        return SimpleNamespace(mid=11, message=object(), user_id=9)

    async def test_waits_for_choice(self):
        listener = self.listener()
        task = asyncio.ensure_future(self.sel.ask_destination(listener))
        await asyncio.sleep(0.05)
        self.assertFalse(task.done(), "ask_destination must wait for a button")
        self.assertTrue(self.sel.apply_dest_choice(listener, "uh:gofile"))
        self.assertEqual(await asyncio.wait_for(task, 2), ("uphoster", "gofile"))

    async def test_leech_choice(self):
        listener = self.listener()
        task = asyncio.ensure_future(self.sel.ask_destination(listener))
        await asyncio.sleep(0.05)
        self.sel.apply_dest_choice(listener, "leech")
        self.assertEqual(await asyncio.wait_for(task, 2), ("leech", ""))

    async def test_cancel_yields_none(self):
        listener = self.listener()
        task = asyncio.ensure_future(self.sel.ask_destination(listener))
        await asyncio.sleep(0.05)
        self.sel.apply_dest_choice(listener, "cancel")
        self.assertIsNone(await asyncio.wait_for(task, 2))

    async def test_timeout_returns_none(self):
        self.sel.DEST_WAIT_SECONDS = 0.05
        listener = self.listener()
        self.assertIsNone(
            await asyncio.wait_for(self.sel.ask_destination(listener), 2)
        )

    async def test_menu_has_expected_options(self):
        listener = self.listener()
        task = asyncio.ensure_future(self.sel.ask_destination(listener))
        await asyncio.sleep(0.05)
        _, buttons = self.sent[0]
        values = [data for _, data in buttons]
        for expected in ("leech", "uh:gofile", "uh:pixeldrain", "uh:telecloud", "cancel"):
            self.assertTrue(
                any(v.endswith(expected) for v in values), f"missing {expected}"
            )
        self.sel.apply_dest_choice(listener, "cancel")
        await asyncio.wait_for(task, 2)


if __name__ == "__main__":
    unittest.main()
