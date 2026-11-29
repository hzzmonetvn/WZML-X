"""Persistent monthly outbound-traffic budget.

Counts real bytes the bot moves over the network (downloads, uploads, Telegram
transfers), not file sizes, so cancelled or retried tasks are still charged.
Counters live in the state file so a restart does not forget what was already
spent; MongoDB is used only as a backup when configured.
"""

from json import dumps, loads
from logging import getLogger
from os import path as ospath
from time import time

from aiofiles import open as aiopen
from aiofiles.os import makedirs, path as aiopath

from ...core.config_manager import Config

LOGGER = getLogger(__name__)
BYTES_PER_GB = 1024 ** 3
PERIOD_SECONDS = 30 * 24 * 60 * 60
STATE_PATH = "configs/bandwidth.json"


class BandwidthTracker:
    def __init__(self):
        self.used = 0
        self.period_start = 0
        self._unsaved = 0
        self._last_save = 0.0

    def _limit_bytes(self):
        try:
            limit_gb = float(Config.BANDWIDTH_LIMIT_GB or 0)
        except (TypeError, ValueError):
            return 0
        return int(limit_gb * BYTES_PER_GB) if limit_gb > 0 else 0

    def _roll_period(self):
        now = time()
        if not self.period_start:
            self.period_start = now
            return
        if now - self.period_start >= PERIOD_SECONDS:
            periods = int((now - self.period_start) // PERIOD_SECONDS)
            self.period_start += periods * PERIOD_SECONDS
            self.used = 0
            LOGGER.info("bandwidth: new 30-day period started")

    async def load(self):
        try:
            if await aiopath.exists(STATE_PATH):
                async with aiopen(STATE_PATH, "r") as f:
                    data = loads(await f.read())
                self.used = int(data.get("used", 0))
                self.period_start = float(data.get("period_start", 0))
        except Exception as err:
            LOGGER.warning(f"bandwidth: cannot read state: {err}")
        if not self.period_start:
            self.period_start = time()
        self._roll_period()
        await self._save()

    async def _save(self, force=False):
        now = time()
        if not force and now - self._last_save < 30:
            return
        self._last_save = now
        try:
            await makedirs(ospath.dirname(STATE_PATH), exist_ok=True)
            async with aiopen(STATE_PATH, "w") as f:
                await f.write(
                    dumps(
                        {
                            "used": self.used,
                            "period_start": self.period_start,
                            "updated": int(now),
                        }
                    )
                )
            self._unsaved = 0
        except Exception as err:
            LOGGER.warning(f"bandwidth: cannot write state: {err}")

    async def add(self, nbytes):
        """Charge real transferred bytes. Called for every direction."""
        try:
            nbytes = int(nbytes)
        except (TypeError, ValueError):
            return
        if nbytes <= 0:
            return
        self._roll_period()
        self.used += nbytes
        self._unsaved += nbytes
        await self._save()

    def snapshot(self):
        limit = self._limit_bytes()
        remaining = max(0, limit - self.used) if limit else 0
        return {
            "used": self.used,
            "limit": limit,
            "remaining": remaining,
            "period_start": self.period_start,
            "reset_at": self.period_start + PERIOD_SECONDS,
            "exceeded": bool(limit and self.used >= limit),
        }

    def can_start(self):
        """False when a new task must not begin because the budget is spent."""
        limit = self._limit_bytes()
        return not (limit and self.used >= limit)


bandwidth = BandwidthTracker()


def get_readable_bytes(nbytes):
    value = float(nbytes or 0)
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if value < 1024 or unit == "TB":
            return f"{value:.2f}{unit}" if unit != "B" else f"{int(value)}B"
        value /= 1024
    return f"{value:.2f}TB"


_reserved = 0


def reserve(nbytes):
    """Bill a file transfer up front so a cancelled send is still counted."""
    global _reserved
    try:
        nbytes = int(nbytes)
    except (TypeError, ValueError):
        return 0
    if nbytes > 0:
        _reserved += nbytes
    return nbytes


async def charge_reserved():
    """Move everything reserved since the last call into the spend counter."""
    global _reserved
    if _reserved:
        amount, _reserved = _reserved, 0
        await bandwidth.add(amount)


async def charge(nbytes):
    global _reserved
    try:
        nbytes = int(nbytes)
    except (TypeError, ValueError):
        return
    if nbytes > 0:
        _reserved = max(0, _reserved - nbytes)
        await bandwidth.add(nbytes)
