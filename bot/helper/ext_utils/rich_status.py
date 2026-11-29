"""Rich-message tables for task and system status.

Pyrogram's InputRichBlock* classes take raw.types.Text* nodes (the
types.RichText* family describes messages that arrived and cannot be sent).
"""

from time import time

from psutil import cpu_percent, disk_usage, virtual_memory
from pyrogram.raw.types import (
    TextBold,
    TextConcat,
    TextCustomEmoji,
    TextFixed,
    TextPlain,
)
from pyrogram.types import (
    InputRichBlockDivider,
    InputRichBlockParagraph,
    InputRichBlockTable,
    InputRichBlockTableCell,
)

ICONS = {
    "user": ("5357428667569948200", "\U0001F642"),
    "status": ("5355014749920709843", "\U0001F4A1"),
    "progress": ("5436352870637125631", "\U0001F331"),
    "engine": ("5444911439082964023", "\U0001FA90"),
    "mode": ("5363882032025849098", "\U0001F380"),
    "system": ("5363840027245696377", "\U0001F3E0"),
    "speed": ("5425060482492938850", "⚡"),
    "cancel": ("5416076321442777828", "❌"),
}

BAR_FILLED = "■"
BAR_EMPTY = "□"
BAR_CELLS = 12


def _plain(text):
    return TextPlain(text=str(text))


def _icon(key):
    emoji_id, fallback = ICONS[key]
    return TextCustomEmoji(document_id=int(emoji_id), alt=fallback)


def _label(key, text):
    return TextConcat(texts=[_icon(key), _plain(" " + str(text))])


def _bold(text):
    return TextBold(text=_plain(text))


def _code(text):
    return TextFixed(text=_plain(text))


def progress_bar(percent):
    try:
        done = int(round(max(0.0, min(100.0, float(percent))) / 100 * BAR_CELLS))
    except (TypeError, ValueError):
        done = 0
    return BAR_FILLED * done + BAR_EMPTY * (BAR_CELLS - done)


def _row(label_key, label, value, cell=None):
    cells = [InputRichBlockTableCell(text=_label(label_key, label), valign_middle=True)]
    if value is not None or cell is not None:
        cells.append(
            InputRichBlockTableCell(
                text=cell if cell is not None else _code(value), valign_middle=True
            )
        )
    return cells


def _safe(fn, default=None):
    try:
        return fn()
    except Exception:
        return default


def _table(rows):
    return InputRichBlockTable(
        title="", rows=rows, bordered=False, striped=False, compact=True
    )


def task_table(task, user, cancel_callback=None):
    listener = task.listener
    rows = [
        [
            InputRichBlockTableCell(
                text=_code(_bold(str(listener.name or "")[:200])),
                header=True,
                align_center=True,
                valign_middle=True,
                colspan=2,
            )
        ]
    ]

    uid = getattr(user, "id", 0) or 0
    name = getattr(user, "first_name", None) or "User"
    # Plain text keeps the message sendable without resolving the peer first.
    who = _bold(name)
    rows.append(
        [
            InputRichBlockTableCell(text=_label("user", "User"), valign_middle=True),
            InputRichBlockTableCell(
                text=TextConcat(texts=[who, _plain(f" · {uid}")]),
                valign_middle=True,
            ),
        ]
    )

    tstatus = _safe(task.status, "") or ""
    rows.append(_row("status", "Status", None, cell=_bold(tstatus)))

    percent = str(_safe(task.progress, "0") or "0").rstrip("%")
    rows.append(_row("progress", "Progress", f"{progress_bar(percent)}  {percent}%"))
    rows.append(_row("progress", "Done", _safe(task.processed_bytes, "-")))
    rows.append(_row("user", "Size", _safe(task.size, "-")))
    rows.append(_row("speed", "Speed", _safe(task.speed, "-")))
    rows.append(_row("status", "ETA", _safe(task.eta, "-")))
    if hasattr(task, "seeders_num"):
        seeds = _safe(task.seeders_num, 0)
        peers = _safe(task.leechers_num, 0)
        rows.append(_row("speed", "Seeders / Leechers", f"{seeds} / {peers}"))
    rows.append(_row("engine", "Engine", str(_safe(lambda: task.engine, "-"))))
    mode = getattr(listener, "mode", None) or ("", "")
    rows.append(_row("mode", "Mode", str(mode[0])))

    if cancel_callback:
        rows.append(
            [
                InputRichBlockTableCell(
                    text=TextConcat(
                        texts=[
                            _icon("cancel"),
                            _plain(f" Cancel task {cancel_callback.split()[-1]}"),
                        ]
                    ),
                    colspan=2,
                    align_center=True,
                    valign_middle=True,
                )
            ]
        )
    return _table(rows)


def readable_time(seconds):
    try:
        seconds = int(seconds)
    except (TypeError, ValueError):
        return "-"
    if seconds <= 0:
        return "0s"
    days, seconds = divmod(seconds, 86400)
    hours, seconds = divmod(seconds, 3600)
    minutes, seconds = divmod(seconds, 60)
    parts = []
    if days:
        parts.append(f"{days}d")
    if hours:
        parts.append(f"{hours}h")
    if minutes:
        parts.append(f"{minutes}m")
    if seconds and not days:
        parts.append(f"{seconds}s")
    return " ".join(parts) or "0s"


def bandwidth_text():
    from .bandwidth import bandwidth, get_readable_bytes

    snap = bandwidth.snapshot()
    if not snap["limit"]:
        return f"{get_readable_bytes(snap['used'])} used (no cap)"
    return (
        f"{get_readable_bytes(snap['remaining'])} left of "
        f"{get_readable_bytes(snap['limit'])}"
    )


def system_table(uptime_seconds, download_dir):
    disk = disk_usage(download_dir)
    rows = [
        [
            InputRichBlockTableCell(
                text=TextConcat(texts=[_icon("system"), _bold(" System Status")]),
                header=True,
                colspan=2,
                align_center=True,
                valign_middle=True,
            )
        ],
        _row("engine", "CPU / RAM", f"{cpu_percent()}% / {virtual_memory().percent}%"),
        _row("progress", "Free disk", f"{disk.free / 1024 ** 3:.2f}GB"),
        _row("system", "Uptime", readable_time(uptime_seconds)),
        _row("speed", "Bandwidth", bandwidth_text()),
    ]
    return _table(rows)


def system_blocks(uptime_seconds, download_dir):
    return [InputRichBlockDivider(), system_table(uptime_seconds, download_dir)]


def build_rich_status(tasks, sid, is_user):
    """Blocks for /status: one table per task, then the system table."""
    from ... import DOWNLOAD_DIR, bot_start_time

    blocks = []
    for index, task in enumerate(tasks, start=1):
        user = getattr(task.listener.message, "from_user", None)
        gid = (_safe(task.gid, "") or "")[:12]
        cancel = f"cancel ask {gid}" if gid else None
        blocks.append(
            InputRichBlockParagraph(
                text=_bold(f"{index}. {task.listener.name or ''}")
            )
        )
        blocks.append(task_table(task, user, cancel))
    blocks.extend(system_blocks(time() - bot_start_time, DOWNLOAD_DIR))
    return blocks

