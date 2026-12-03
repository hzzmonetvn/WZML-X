from re import fullmatch
from urllib.parse import urlsplit


def _github_url(url):
    if not isinstance(url, str):
        return None
    try:
        parts = urlsplit(url)
    except ValueError:
        return None
    if (
        parts.scheme in ("http", "https")
        and parts.netloc.lower() in ("github.com", "raw.githubusercontent.com")
        and not any(char.isspace() or ord(char) < 32 or char == "\\" for char in url)
    ):
        return parts
    return None


def github_actions_link(url):
    """Return the Nightly Link URL and whether it points to a single artifact."""
    parts = _github_url(url)
    if not parts or parts.hostname != "github.com":
        return None
    match = fullmatch(
        r"/([A-Za-z0-9-]+/[A-Za-z0-9_.-]+)"
        r"/(?:actions/artifacts|actions/runs/[0-9]+/artifacts|suites/[0-9]+/artifacts)"
        r"/([0-9]+)/?",
        parts.path,
    )
    if match:
        repo, artifact_id = match.groups()
        return f"https://nightly.link/{repo}/actions/artifacts/{artifact_id}.zip", True
    if fullmatch(r"/[A-Za-z0-9-]+/[A-Za-z0-9_.-]+/actions/runs/[0-9]+/?", parts.path):
        return f"https://nightly.link{parts.path.rstrip('/')}", False
    return None


def is_github_download(url):
    """Recognize ordinary GitHub file downloads; repository pages are not files."""
    parts = _github_url(url)
    if not parts:
        return False
    path = parts.path.rstrip("/").split("/")[1:]
    if len(path) < 4 or not all(path[:2]):
        return False
    if parts.hostname == "raw.githubusercontent.com":
        return True
    return (
        path[2] in ("archive", "raw")
        or (len(path) >= 6 and path[2:4] == ["releases", "download"])
        or (len(path) >= 6 and path[2:5] == ["releases", "latest", "download"])
    )


def is_proxy_eligible(url):
    # Never pass signed or query-bearing URLs to third-party proxies.
    return is_github_download(url) and "?" not in url and "#" not in url
