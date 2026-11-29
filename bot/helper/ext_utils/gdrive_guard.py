from asyncio import to_thread
from configparser import RawConfigParser
from logging import getLogger
from urllib.parse import urlparse

from ... import sudo_users
from ...core.config_manager import Config
from .links_utils import is_gdrive_id, is_rclone_path

LOGGER = getLogger(__name__)
GDRIVE_BLOCK_MESSAGE = (
    "Copying Google Drive to Google Drive is disabled for this account. "
    "Use another destination or ask the bot owner to grant access."
)

_GDRIVE_HOSTS = ("drive.google.com", "drive.usercontent.google.com", "docs.google.com")


def is_owner_or_sudo(user_id, user_dict):
    return bool(
        user_id == Config.OWNER_ID or user_dict.get("SUDO") or user_id in sudo_users
    )


def _is_gdrive_source(link):
    if not isinstance(link, str):
        return False
    host = urlparse(link).hostname or ""
    return host.removeprefix("www.") in _GDRIVE_HOSTS


def _resolve_remote_path(config_path, remote, seen=()):
    config = RawConfigParser()
    with open(config_path, "r", encoding="utf-8") as f:
        config.read_string(f.read())
    if not config.has_section(remote) or remote in seen:
        return ""
    kind = (config.get(remote, "type", fallback="") or "").strip().lower()
    if kind == "alias":
        target = (config.get(remote, "remote", fallback="") or "").strip()
        if ":" not in target:
            return ""
        return _resolve_remote_path(
            config_path, target.split(":", 1)[0], seen + (remote,)
        )
    return kind


async def is_rclone_gdrive(dest, config_path):
    if not is_rclone_path(dest):
        return False
    path = dest.split(":", 1)[1] if dest.startswith("mrcc:") else dest
    if ":" not in path:
        return False
    remote = path.split(":", 1)[0]
    try:
        kind = await to_thread(_resolve_remote_path, config_path, remote)
        return kind == "drive"
    except Exception as err:
        LOGGER.warning(f"gdrive_guard: cannot read {config_path}: {err}")
        return False


async def is_gdrive_destination(listener):
    up_dest = listener.up_dest or ""
    if is_gdrive_id(up_dest) or up_dest == "gdl":
        return True
    if is_rclone_path(up_dest):
        return await is_rclone_gdrive(
            up_dest, listener.get_config_path(up_dest)
        )
    return False


def blocked_extensions(user_dict=None):
    """Configured extensions refused by Google Drive (owner setting wins)."""
    raw = (user_dict or {}).get("GDRIVE_BLOCKED_EXTENSIONS") or Config.GDRIVE_BLOCKED_EXTENSIONS
    if isinstance(raw, (list, tuple)):
        items = raw
    else:
        items = str(raw or "").split()
    return {
        item.strip().lstrip(".").lower()
        for item in items
        if item and item.strip()
    }


def blocked_extension(name, user_dict=None):
    """Return a message when this filename may not be uploaded to Drive."""
    exts = blocked_extensions(user_dict)
    if not exts or not name:
        return None
    suffix = name.rsplit(".", 1)[-1].lower() if "." in name else ""
    if suffix in exts:
        return (
            f"Google Drive refuses .{suffix} files on this bot. "
            "Use another destination such as /uphoster or /leech."
        )
    return None


async def blocked_gdrive_to_gdrive(listener):
    """Return a message when a Google Drive source would be copied to Drive."""
    if listener.is_leech or listener.is_uphoster or listener.is_clone:
        return None
    if is_owner_or_sudo(listener.user_id, listener.user_dict):
        return None
    if not _is_gdrive_source(listener.link):
        return None
    if not await is_gdrive_destination(listener):
        return None
    return GDRIVE_BLOCK_MESSAGE
