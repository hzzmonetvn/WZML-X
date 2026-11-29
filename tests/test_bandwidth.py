import sys
import unittest
from pathlib import Path
from types import ModuleType, SimpleNamespace
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
MODULE = ROOT / "bot/helper/ext_utils/bandwidth.py"
GB = 1024 ** 3


class _FakeFile:
    def __init__(self, store, key, mode):
        self.store, self.key, self.mode = store, key, mode

    async def __aenter__(self):
        return self

    async def __aexit__(self, *a):
        return False

    async def read(self):
        return self.store.get(self.key, "")

    async def write(self, data):
        self.store[self.key] = data


def load(limit_gb, store=None):
    store = {} if store is None else store

    aiofiles = ModuleType("aiofiles")
    aiofiles.open = lambda path, mode="r", **kw: _FakeFile(store, path, mode)
    aiofiles_os = ModuleType("aiofiles.os")
    aiofiles_os.makedirs = lambda *a, **k: _noop()
    async def _aexists(path):
        return _exists(store, path)

    aiofiles_os.path = SimpleNamespace(exists=_aexists)
    core = ModuleType("_b.core")
    cm = ModuleType("_b.core.config_manager")
    cm.Config = SimpleNamespace(BANDWIDTH_LIMIT_GB=limit_gb)
    stubs = {
        "aiofiles": aiofiles,
        "aiofiles.os": aiofiles_os,
        "_b": ModuleType("_b"),
        "_b.core": core,
        "_b.core.config_manager": cm,
    }
    source = MODULE.read_text()
    source = source.replace("from ...core.config_manager import Config", "from _b.core.config_manager import Config")
    module = ModuleType("_b.bw")
    with patch.dict(sys.modules, stubs):
        exec(compile(source, str(MODULE), "exec"), module.__dict__)
    return module, store


async def _noop():
    return None


def _exists(store, path):
    return path in store


class BandwidthTest(unittest.IsolatedAsyncioTestCase):
    async def test_accumulates_and_reports_remaining(self):
        mod, _ = load(2)
        await mod.bandwidth.load()
        await mod.bandwidth.add(GB // 2)
        snap = mod.bandwidth.snapshot()
        self.assertEqual(snap["used"], GB // 2)
        self.assertEqual(snap["limit"], 2 * GB)
        self.assertEqual(snap["remaining"], 2 * GB - GB // 2)
        self.assertFalse(snap["exceeded"])

    async def test_blocks_new_tasks_when_spent(self):
        mod, _ = load(1)
        await mod.bandwidth.load()
        self.assertTrue(mod.bandwidth.can_start())
        await mod.bandwidth.add(GB)
        self.assertFalse(mod.bandwidth.can_start())
        self.assertTrue(mod.bandwidth.snapshot()["exceeded"])

    async def test_zero_limit_disables_cap(self):
        mod, _ = load(0)
        await mod.bandwidth.load()
        await mod.bandwidth.add(500 * GB)
        self.assertTrue(mod.bandwidth.can_start())
        self.assertFalse(mod.bandwidth.snapshot()["exceeded"])

    async def test_state_survives_reload(self):
        store = {}
        mod, _ = load(5, store)
        await mod.bandwidth.load()
        await mod.bandwidth.add(3 * GB)
        await mod.bandwidth._save(force=True)
        self.assertTrue(store, "state file was not written")
        mod2, _ = load(5, store)
        await mod2.bandwidth.load()
        self.assertEqual(mod2.bandwidth.used, 3 * GB)

    async def test_cancelled_task_bytes_still_counted(self):
        """Bytes are charged as they arrive, so a cancel keeps the spend."""
        mod, _ = load(10)
        await mod.bandwidth.load()
        await mod.bandwidth.add(GB)  # partial download
        await mod.bandwidth.add(GB)  # more, then user cancels
        self.assertEqual(mod.bandwidth.snapshot()["used"], 2 * GB)

    async def test_period_rolls_after_30_days(self):
        mod, _ = load(1)
        await mod.bandwidth.load()
        await mod.bandwidth.add(GB)
        self.assertFalse(mod.bandwidth.can_start())
        # pretend the period began 31 days ago
        mod.bandwidth.period_start -= 31 * 24 * 3600
        mod.bandwidth._roll_period()
        self.assertEqual(mod.bandwidth.used, 0)
        self.assertTrue(mod.bandwidth.can_start())

    async def test_reserve_and_charge(self):
        mod, _ = load(10)
        await mod.bandwidth.load()
        mod.reserve(GB)
        await mod.charge_reserved()
        self.assertEqual(mod.bandwidth.snapshot()["used"], GB)
        await mod.charge(GB // 2)
        self.assertEqual(mod.bandwidth.snapshot()["used"], GB + GB // 2)

    def test_readable_bytes(self):
        mod, _ = load(1)
        self.assertEqual(mod.get_readable_bytes(0), "0B")
        self.assertEqual(mod.get_readable_bytes(1536), "1.50KB")
        self.assertEqual(mod.get_readable_bytes(GB), "1.00GB")


if __name__ == "__main__":
    unittest.main()
