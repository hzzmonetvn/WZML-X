import asyncio
import sys
import unittest
from pathlib import Path
from types import ModuleType, SimpleNamespace
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
SELECT = ROOT / "bot/helper/mirror_leech_utils/download_utils/sourceforge_select.py"
MIRRORS = ROOT / "bot/helper/ext_utils/sourceforge_mirrors.py"


def load_module(path, name, stubs):
    module = ModuleType(name)
    source = path.read_text()
    for old, new in stubs.items():
        source = source.replace(old, new)
    with patch.dict(sys.modules, _skeleton(name, stubs)):
        exec(compile(source, str(path), "exec"), module.__dict__)
    return module


def _skeleton(name, stubs):
    """Create the package chain plus any stub modules the source imports."""
    parts = name.split(".")
    mods = {}
    for i in range(1, len(parts) + 1):
        pkg = ".".join(parts[:i])
        mods[pkg] = ModuleType(pkg)
        mods[pkg].__path__ = []
    for old, new in stubs.items():
        if old.startswith("from ") and " import " in old:
            target = new.split(" import ")[0].replace("from ", "")
            if target and target not in mods:
                mods[target] = ModuleType(target)
    return mods


class SelectTest(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.sent = []
        self.ranked = [("zenlayer", 300), ("netix", 650)]
        self.mirrors = ModuleType("_sf.mirrors")
        self.mirrors.is_sourceforge = lambda u: isinstance(u, str) and "sourceforge.net" in u
        self.mirrors.rank_mirrors = self._rank
        buttons = ModuleType("_sf.buttons")
        buttons.ButtonMaker = _Buttons
        messages = ModuleType("_sf.messages")
        messages.send_message = self._send
        aiohttp = ModuleType("aiohttp")

        class _Session:
            async def __aenter__(self):
                return self

            async def __aexit__(self, *a):
                return False

        aiohttp.ClientSession = _Session
        aiohttp.ClientTimeout = object
        stubs = {
            "aiohttp": aiohttp,
            "_sf": ModuleType("_sf"),
            "_sf.mirrors": self.mirrors,
            "_sf.buttons": buttons,
            "_sf.messages": messages,
        }
        mods = sys.modules.copy()
        mods.update(stubs)
        module = ModuleType("_sf.sel")
        source = SELECT.read_text()
        source = source.replace("from .... import LOGGER", "import logging\nLOGGER = logging.getLogger('t')")
        source = source.replace(
            "from ...ext_utils.sourceforge_mirrors import rank_mirrors",
            "from _sf.mirrors import rank_mirrors",
        )
        source = source.replace(
            "from ...telegram_helper.button_build import ButtonMaker",
            "from _sf.buttons import ButtonMaker",
        )
        source = source.replace(
            "from ...telegram_helper.message_utils import send_message",
            "from _sf.messages import send_message",
        )
        with patch.dict(sys.modules, stubs):
            exec(compile(source, str(SELECT), "exec"), module.__dict__)
        self.sel = module

    async def _rank(self, session, url, mirrors=None):
        return self.ranked

    async def _send(self, message, text, buttons=None, *a, **kw):
        self.sent.append(text)
        return SimpleNamespace(id=1)

    def listener(self):
        return SimpleNamespace(mid=7, name="f.zip", message=object(), user_id=5)

    async def test_waits_for_user_choice(self):
        """The download must not continue until a button is pressed."""
        listener = self.listener()
        task = asyncio.ensure_future(self.sel.ask_mirror(listener, "https://sourceforge.net/x"))
        await asyncio.sleep(0.05)
        self.assertFalse(task.done(), "ask_mirror returned before the user chose")
        self.assertTrue(self.sel.apply_choice(listener, "netix"))
        mirror = await asyncio.wait_for(task, 2)
        self.assertEqual(mirror, "netix")

    async def test_defaults_to_fastest_after_timeout(self):
        self.sel.MIRROR_WAIT_SECONDS = 0.05
        listener = self.listener()
        mirror = await asyncio.wait_for(
            self.sel.ask_mirror(listener, "https://sourceforge.net/x"), 2
        )
        self.assertEqual(mirror, "zenlayer")

    async def test_cancel_choice_is_returned(self):
        listener = self.listener()
        task = asyncio.ensure_future(self.sel.ask_mirror(listener, "https://sourceforge.net/x"))
        await asyncio.sleep(0.05)
        self.sel.apply_choice(listener, "cancel")
        self.assertEqual(await asyncio.wait_for(task, 2), "cancel")

    def test_with_mirror_sets_parameter(self):
        url = "https://sourceforge.net/projects/a/files/b/c.zip/download"
        out = self.sel.with_mirror(url, "zenlayer")
        self.assertIn("use_mirror=zenlayer", out)

    def test_with_mirror_replaces_existing(self):
        url = "https://sourceforge.net/p/x/download?use_mirror=old&keep=1"
        out = self.sel.with_mirror(url, "new")
        self.assertNotIn("use_mirror=old", out)
        self.assertIn("use_mirror=new", out)
        self.assertIn("keep=1", out)


class _Buttons:
    def __init__(self):
        self.items = []

    def data_button(self, text, data, **kw):
        self.items.append((text, data))

    def build_menu(self, **kw):
        return self.items


if __name__ == "__main__":
    unittest.main()
