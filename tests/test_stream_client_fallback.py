import ast
import asyncio
import unittest
from collections import OrderedDict
from pathlib import Path
from time import monotonic
from types import SimpleNamespace
from unittest.mock import AsyncMock


SOURCE = (
    Path(__file__).resolve().parents[1] / "bot/helper/telegram_helper/tg_stream.py"
)


class PeerIdInvalid(Exception):
    pass


def load_stream(helper, main):
    names = {
        "StreamGone", "NoClientAvailable", "get_fid", "StreamPool", "HypertgStream",
        "probe",
    }
    tree = ast.parse(SOURCE.read_text())
    tree.body = [node for node in tree.body if getattr(node, "name", None) in names]
    loads = {1: 0}
    scope = dict(
        Lock=asyncio.Lock,
        shield=asyncio.shield,
        monotonic=monotonic,
        _FID_TTL=60,
        _STICKY_TTL=60,
        _fid_cache=OrderedDict(),
        _fid_locks={},
        _fid_of=lambda message: message,
        _evict_fids=lambda: None,
        MtprotoPool=lambda clients: clients,
        HypertgTransfer=SimpleNamespace(_location=lambda fid: fid),
        TgClient=SimpleNamespace(stream_bots={}, helper_bots={1: helper}, bot=main),
        get_global_work_loads=lambda: loads,
        **dict.fromkeys(
            ("ChannelInvalid", "ChannelPrivate", "MessageIdInvalid", "PeerIdInvalid"),
            PeerIdInvalid,
        ),
    )
    exec(compile(tree, str(SOURCE), "exec"), scope)
    scope["POOL"] = scope["StreamPool"]()
    return scope, loads


class StreamFallbackTest(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.media = SimpleNamespace(dc_id=2, file_size=100, file_name="example.bin")
        self.helper = SimpleNamespace(get_messages=AsyncMock(side_effect=KeyError))
        self.main = SimpleNamespace(get_messages=AsyncMock(return_value=self.media))
        self.stream, self.loads = load_stream(self.helper, self.main)
        self.transfer = self.stream["HypertgStream"](
            -100123, 7, SimpleNamespace(clients=4, max_per_client=2)
        )

    async def test_download_falls_back_and_releases_bookings(self):
        await self.transfer.open()
        self.assertEqual(self.transfer._idxs, [0])
        self.assertEqual(self.transfer.size, 100)
        self.assertEqual(self.loads[1], 0)
        await self.transfer._release()
        self.assertEqual(self.stream["POOL"]._main_loads[0], 0)

    async def test_probe_falls_back(self):
        info = await self.stream["probe"](-100123, 7)
        self.assertEqual(info["name"], "example.bin")

    async def test_preferred_helper_still_used(self):
        self.helper.get_messages.side_effect = None
        self.helper.get_messages.return_value = self.media
        await self.transfer.open()
        self.assertEqual(self.transfer._idxs, [1])
        self.main.get_messages.assert_not_awaited()
        await self.transfer._release()
        self.assertEqual(self.loads[1], 0)

    async def test_unavailable_media_is_not_a_server_error(self):
        self.main.get_messages.side_effect = PeerIdInvalid
        with self.assertRaises(self.stream["StreamGone"]):
            await self.transfer.open()
        self.assertEqual(self.loads[1], 0)
        self.assertEqual(self.stream["POOL"]._main_loads[0], 0)
