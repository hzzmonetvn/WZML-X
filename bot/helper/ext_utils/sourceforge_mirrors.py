from asyncio import Semaphore, TimeoutError, gather
from re import findall
from time import monotonic
from urllib.parse import urlparse

from aiohttp import ClientSession, ClientTimeout

from ... import LOGGER

MIRROR_CHOICES_URL = "https://sourceforge.net/settings/mirror_choices"
PROBE_TIMEOUT = 8
PROBE_CONCURRENCY = 8


def is_sourceforge(url):
    if not isinstance(url, str):
        return False
    return urlparse(url).hostname == "sourceforge.net"


def _project_and_file(url):
    parts = [p for p in urlparse(url).path.split("/") if p]
    if "projects" not in parts or "files" not in parts:
        return "", ""
    project = parts[parts.index("projects") + 1]
    path = parts[parts.index("files") + 1 :]
    if path and path[-1] == "download":
        path = path[:-1]
    return project, "/".join(path)


async def _real_project(session, url):
    async with session.get(
        url, allow_redirects=False, timeout=ClientTimeout(total=PROBE_TIMEOUT)
    ) as res:
        location = res.headers.get("Location", "")
    parts = [p for p in urlparse(location).path.split("/") if p]
    if "projects" in parts:
        return parts[parts.index("projects") + 1]
    return ""


async def list_mirrors(session, url):
    """Mirror ids SourceForge offers for this file, minus auto-select."""
    project, filename = _project_and_file(url)
    if not project or not filename:
        return []
    async with session.get(
        MIRROR_CHOICES_URL,
        params={"projectname": project, "filename": filename},
        timeout=ClientTimeout(total=PROBE_TIMEOUT),
    ) as res:
        html = await res.text()
    ids = findall(r'for="mirror_([^"]+)"', html)
    if not ids and (real := await _real_project(session, url)) and real != project:
        async with session.get(
            MIRROR_CHOICES_URL,
            params={"projectname": real, "filename": filename},
            timeout=ClientTimeout(total=PROBE_TIMEOUT),
        ) as res:
            ids = findall(r'for="mirror_([^"]+)"', await res.text())
    return [m for m in dict.fromkeys(ids) if m != "autoselect"]


async def _probe(session, url, mirror, semaphore):
    async with semaphore:
        start = monotonic()
        try:
            async with session.get(
                url,
                params={"use_mirror": mirror},
                allow_redirects=False,
                timeout=ClientTimeout(total=PROBE_TIMEOUT),
            ) as res:
                if res.status not in (200, 301, 302):
                    return mirror, None
        except (TimeoutError, Exception) as err:
            LOGGER.debug(f"sourceforge: mirror {mirror} probe failed: {err}")
            return mirror, None
        return mirror, monotonic() - start


async def rank_mirrors(session, url, mirrors=None):
    """[(mirror, latency_ms)] fastest first; unreachable mirrors are dropped."""
    if mirrors is None:
        mirrors = await list_mirrors(session, url)
    if not mirrors:
        return []
    gate = Semaphore(PROBE_CONCURRENCY)
    results = await gather(*(_probe(session, url, m, gate) for m in mirrors))
    ranked = [(m, ms) for m, ms in results if ms is not None]
    ranked.sort(key=lambda item: item[1])
    return [(m, round(ms * 1000)) for m, ms in ranked]


async def pick_mirror(url):
    async with ClientSession() as session:
        ranked = await rank_mirrors(session, url)
    return ranked
