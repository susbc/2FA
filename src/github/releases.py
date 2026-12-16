"""Check this project's public releases independently of GitHub sign-in."""

import asyncio
import re

import httpx

from src.config import Config

REPOSITORY = "susbc/2FA"
RELEASES_URL = f"https://github.com/{REPOSITORY}/releases/latest"
LATEST_API = f"{Config.GITHUB_API_BASE}/repos/{REPOSITORY}/releases/latest"
_TIMEOUT = 5.0


def _version(tag: object) -> tuple[int, ...] | None:
    """Accept stable release tags only, including the project's v prefix."""
    if not isinstance(tag, str) or len(tag) > 32:
        return None
    match = re.fullmatch(r"[vV]?([0-9]+)\.([0-9]+)\.([0-9]+)", tag)
    return tuple(map(int, match.groups())) if match else None


async def check_for_update() -> str | None:
    """Return a newer public version, or stay quiet if GitHub is unavailable."""
    current = _version(Config.APP_VERSION)
    if not current:
        return None
    try:
        async with httpx.AsyncClient(timeout=_TIMEOUT) as client:
            response = await asyncio.wait_for(
                client.get(LATEST_API, headers={"Accept": "application/vnd.github+json"}),
                timeout=_TIMEOUT,
            )
        if response.status_code != 200:
            return None
        release = response.json()
    except (httpx.HTTPError, OSError, asyncio.TimeoutError, ValueError, ImportError):
        return None

    if not isinstance(release, dict) or release.get("draft") or release.get("prerelease"):
        return None
    latest = _version(release.get("tag_name"))
    if latest and latest > current:
        return ".".join(map(str, latest))
    return None
