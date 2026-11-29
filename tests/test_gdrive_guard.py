import asyncio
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
    ext = ModuleType("_t.bot.helper.ext_utils")
    links = ModuleType("_t.bot.helper.ext_utils.links_utils")
    links.is_gdrive_id = lambda v: v in ("root", "gdl") or (
        isinstance(v, str) and v.replace("mtp:", "").isdigit() and len(v) > 18
    )
    links.is_rclone_path = lambda v: isinstance(v, str) and ":" in v and "://" not in v
    for name, mod in (
        ("_t", ModuleType("_t")),
        ("_t.bot", bot),
        ("_t.bot.core", core),
        ("_t.bot.core.config_manager", core_config),
        ("_t.bot.helper", ModuleType("_t.bot.helper")),
        ("_t.bot.helper.ext_utils", ext),
        ("_t.bot.helper.ext_utils.links_utils", links),
    ):
        sys.modules[name] = mod
    sys.modules["_t.bot"].sudo_users = set(sudo)
    source = GUARD.read_text().replace("from ... import sudo_users", "from _t.bot import sudo_users")
    source = source.replace("from ...core.config_manager", "from _t.bot.core.config_manager")
    source = source.replace("from .links_utils", "from _t.bot.helper.ext_utils.links_utils")
    module = ModuleType("_t.guard")
    with patch.dict(sys.modules):
        exec(compile(source, str(GUARD), "exec"), module.__dict__)
    return module


class GuardTest(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.temp = TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.conf = Path(self.temp.name) / "rclone.conf"
        self.conf.write_text(
            "[gdrive]\ntype = drive\n[od]\ntype = onedrive\n"
            "[alias_drive]\ntype = alias\nremote = gdrive:backup\n"
            "[loop]\ntype = alias\nremote = loop:x\n",
            encoding="utf-8",
        )
        self.config = SimpleNamespace(OWNER_ID=1)

    def guard(self, sudo=()):
        return load_guard(self.config, sudo)

    def listener(self, **kw):
        base = dict(
            is_leech=False,
            is_uphoster=False,
            is_clone=False,
            user_id=99,
            user_dict={},
            up_dest="",
        )
        base.update(kw)
        return SimpleNamespace(**base)

    async def test_blocks_integrated_drive_dest(self):
        guard = self.guard()
        err = await guard.blocked_gdrive_upload(self.listener(up_dest="root"))
        self.assertIsNotNone(err)
        err = await guard.blocked_gdrive_upload(self.listener(up_dest="gdl"))
        self.assertIsNotNone(err)

    async def test_blocks_rclone_drive_and_alias_to_drive(self):
        guard = self.guard()
        for dest in ("gdrive:media", "mrcc:alias_drive:x"):
            err = await guard.blocked_gdrive_upload(
                self.listener(
                    up_dest=dest,
                    get_config_path=lambda d: str(self.conf),
                )
            )
            self.assertIsNotNone(err, dest)

    async def test_allows_non_drive_and_other_commands(self):
        guard = self.guard()
        cases = [
            dict(up_dest="od:media", get_config_path=lambda d: str(self.conf)),
            dict(up_dest="loop:x", get_config_path=lambda d: str(self.conf)),
            dict(is_leech=True, up_dest="root"),
            dict(is_uphoster=True, up_dest="root"),
            dict(is_clone=True, up_dest="gdl"),
            dict(user_id=1, up_dest="root"),
            dict(user_dict={"SUDO": True}, up_dest="gdl"),
        ]
        for case in cases:
            err = await guard.blocked_gdrive_upload(self.listener(**case))
            self.assertIsNone(err, case)

    async def test_sudo_set_allows(self):
        guard = self.guard(sudo=(99,))
        err = await guard.blocked_gdrive_upload(self.listener(up_dest="gdl"))
        self.assertIsNone(err)

    async def test_missing_config_does_not_block(self):
        guard = self.guard()
        self.assertFalse(
            await guard.is_rclone_gdrive("ghost:x", "/nonexistent/rclone.conf")
        )


if __name__ == "__main__":
    unittest.main()
