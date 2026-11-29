import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from types import ModuleType, SimpleNamespace
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
GUARD = ROOT / "bot/helper/ext_utils/gdrive_guard.py"


def load_guard(config, sudo=()):
    bot = ModuleType("_t.bot")
    bot.sudo_users = set(sudo)
    core = ModuleType("_t.bot.core")
    core_config = ModuleType("_t.bot.core.config_manager")
    core_config.Config = config
    links = ModuleType("_t.bot.helper.ext_utils.links_utils")
    links.is_gdrive_id = lambda v: v in ("root", "gdl") or (
        isinstance(v, str) and len(v.replace("mtp:", "")) in (19, 33)
    )
    links.is_rclone_path = lambda v: isinstance(v, str) and ":" in v and "://" not in v
    stubs = {
        "_t": ModuleType("_t"),
        "_t.bot": bot,
        "_t.bot.core": core,
        "_t.bot.core.config_manager": core_config,
        "_t.bot.helper": ModuleType("_t.bot.helper"),
        "_t.bot.helper.ext_utils": ModuleType("_t.bot.helper.ext_utils"),
        "_t.bot.helper.ext_utils.links_utils": links,
    }
    bot.sudo_users = set(sudo)
    source = GUARD.read_text()
    source = source.replace("from ... import sudo_users", "from _t.bot import sudo_users")
    source = source.replace("from ...core.config_manager", "from _t.bot.core.config_manager")
    source = source.replace("from .links_utils", "from _t.bot.helper.ext_utils.links_utils")
    module = ModuleType("_t.guard")
    with patch.dict(sys.modules, stubs):
        exec(compile(source, str(GUARD), "exec"), module.__dict__)
    return module


DRIVE_URL = "https://drive.google.com/file/d/1AbCdEfGhIjKlMnOpQrStUvWxYz012345/view"


class GuardTest(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.temp = TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.conf = Path(self.temp.name) / "rclone.conf"
        self.conf.write_text(
            "[gdrive]\ntype = drive\n[od]\ntype = onedrive\n"
            "[alias_drive]\ntype = alias\nremote = gdrive:backup\n",
            encoding="utf-8",
        )
        self.config = SimpleNamespace(OWNER_ID=1, GDRIVE_BLOCKED_EXTENSIONS="exe msi .apk")
        self.guard = load_guard(self.config)

    def listener(self, **kw):
        base = dict(
            is_leech=False,
            is_uphoster=False,
            is_clone=False,
            user_id=99,
            user_dict={},
            up_dest="",
            link=DRIVE_URL,
            get_config_path=lambda d: str(self.conf),
        )
        base.update(kw)
        return SimpleNamespace(**base)

    async def test_blocks_drive_to_drive(self):
        for dest in ("root", "gdl", "1AbCdEfGhIjKlMnOpQrStUvWxYz012345"):
            err = await self.guard.blocked_gdrive_to_gdrive(
                self.listener(up_dest=dest)
            )
            self.assertIsNotNone(err, dest)

    async def test_blocks_drive_to_rclone_drive(self):
        for dest in ("gdrive:media", "mrcc:alias_drive:x"):
            err = await self.guard.blocked_gdrive_to_gdrive(
                self.listener(up_dest=dest)
            )
            self.assertIsNotNone(err, dest)

    async def test_allows_drive_to_non_drive_destination(self):
        for dest in ("od:media", "", "mega:", "gofile"):
            err = await self.guard.blocked_gdrive_to_gdrive(
                self.listener(up_dest=dest)
            )
            self.assertIsNone(err, dest)

    async def test_allows_non_drive_source(self):
        err = await self.guard.blocked_gdrive_to_gdrive(
            self.listener(link="https://example.com/a.zip", up_dest="root")
        )
        self.assertIsNone(err)

    async def test_allows_leech_uphoster_and_privileged(self):
        cases = [
            dict(is_leech=True, up_dest="root"),
            dict(is_uphoster=True, up_dest="root"),
            dict(is_clone=True, up_dest="gdl"),
            dict(user_id=1, up_dest="root"),
            dict(user_dict={"SUDO": True}, up_dest="gdl"),
        ]
        for case in cases:
            err = await self.guard.blocked_gdrive_to_gdrive(self.listener(**case))
            self.assertIsNone(err, case)

    async def test_sudo_users_set_allows(self):
        guard = load_guard(self.config, sudo=(99,))
        err = await guard.blocked_gdrive_to_gdrive(self.listener(up_dest="gdl"))
        self.assertIsNone(err)

    def test_blocked_extension_matches_configured_ones(self):
        g = self.guard
        for name in ("setup.exe", "Setup.EXE", "app.msi", "pkg.apk"):
            self.assertIsNotNone(g.blocked_extension(name), name)
        for name in ("movie.mkv", "archive.zip", "noext", "", None):
            self.assertIsNone(g.blocked_extension(name), name)

    def test_blocked_extension_empty_config_allows_all(self):
        guard = load_guard(SimpleNamespace(OWNER_ID=1, GDRIVE_BLOCKED_EXTENSIONS=""))
        self.assertIsNone(guard.blocked_extension("setup.exe"))

    def test_blocked_extension_user_override_wins(self):
        g = self.guard
        self.assertIsNone(g.blocked_extension("setup.exe", {"GDRIVE_BLOCKED_EXTENSIONS": "iso"}))
        self.assertIsNotNone(g.blocked_extension("disc.iso", {"GDRIVE_BLOCKED_EXTENSIONS": "iso"}))

    async def test_missing_rclone_config_does_not_block(self):
        guard = self.guard
        self.assertFalse(await guard.is_rclone_gdrive("ghost:x", "/nope.conf"))


if __name__ == "__main__":
    unittest.main()
