from asyncio import to_thread
from configparser import RawConfigParser
from logging import getLogger

from ... import sudo_users
from ...core.config_manager import Config
from .links_utils import is_gdrive_id, is_rclone_path

LOGGER = getLogger(__name__)
GDRIVE_BLOCK_MESSAGE = (
    "Mirror to Google Drive is disabled for this account. Use /uphoster or another "
    "destination, or ask the bot owner to grant access."
)


def is_owner_or_sudo(user_id, user_dict):
    return bool(
        user_id == Config.OWNER_ID or user_dict.get("SUDO") or user_id in sudo_users
    )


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


async def blocked_gdrive_upload(listener):
    """Return a message when this task must not upload to Google Drive."""
    if listener.is_leech or listener.is_uphoster or listener.is_clone:
        return None
    if is_owner_or_sudo(listener.user_id, listener.user_dict):
        return None
    up_dest = listener.up_dest or ""
    if is_gdrive_id(up_dest) or up_dest == "gdl":
        return GDRIVE_BLOCK_MESSAGE
    if is_rclone_path(up_dest):
        if await is_rclone_gdrive(up_dest, listener.get_config_path(up_dest)):
            return GDRIVE_BLOCK_MESSAGE
    return None
