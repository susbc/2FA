"""The update endpoint is public and best-effort even on a locked-down network."""

import asyncio
import sys
from pathlib import Path

import httpx
import pytest

from src.config import Config
from src.github import releases

if sys.version_info >= (3, 11):
    import tomllib
else:
    import tomli as tomllib


def test_current_version_matches_packaged_app():
    project = Path(__file__).resolve().parents[1] / "pyproject.toml"
    config = tomllib.loads(project.read_text(encoding="utf-8"))
    assert (
        Config.APP_VERSION
        == config["project"]["version"]
        == config["tool"]["flet"]["build_version"]
    )


@pytest.fixture
def serve(monkeypatch):
    client = httpx.AsyncClient
    monkeypatch.setattr(Config, "APP_VERSION", "1.9.2")

    def install(handler):
        transport = httpx.MockTransport(handler)
        monkeypatch.setattr(httpx, "AsyncClient", lambda **kw: client(transport=transport, **kw))

    return install


async def test_public_request_without_login_or_local_account_data(serve):
    requests = []

    def respond(request):
        requests.append(request)
        return httpx.Response(200, json={"tag_name": "v1.10.0", "html_url": "https://example.org"})

    serve(respond)
    assert await releases.check_for_update() == "1.10.0"
    (request,) = requests
    assert request.method == "GET"
    assert str(request.url) == "https://api.github.com/repos/susbc/2FA/releases/latest"
    assert "authorization" not in request.headers and "cookie" not in request.headers
    assert not request.content
    assert releases.RELEASES_URL == "https://github.com/susbc/2FA/releases/latest"


async def test_unknown_local_build_does_not_attempt_a_request(monkeypatch):
    monkeypatch.setattr(Config, "APP_VERSION", "local")
    monkeypatch.setattr(httpx, "AsyncClient", lambda **kw: pytest.fail("unexpected HTTP request"))
    assert await releases.check_for_update() is None


async def test_unsupported_proxy_configuration_is_quiet(monkeypatch):
    def missing_proxy_support(**kwargs):
        raise ImportError("socksio not installed")

    monkeypatch.setattr(httpx, "AsyncClient", missing_proxy_support)
    assert await releases.check_for_update() is None


@pytest.mark.parametrize(
    ("data", "expected"),
    [
        ({"tag_name": "1.9.3"}, "1.9.3"),
        ({"tag_name": "v2.0.0"}, "2.0.0"),
        ({"tag_name": "v1.9.2"}, None),
        ({"tag_name": "1.8.11"}, None),
        ({"tag_name": "v2.0.0", "draft": True}, None),
        ({"tag_name": "v2.0.0", "prerelease": True}, None),
        ({"tag_name": "v2.0.0-rc.1"}, None),
        ({"tag_name": "v2.0.0/other"}, None),
        ({"tag_name": "2FA"}, None),
        ({"tag_name": 123}, None),
        ({"tag_name": "9" * 5000 + ".0.0"}, None),
        ({}, None),
        ([], None),
    ],
)
async def test_only_newer_stable_versions_trigger_a_notice(serve, data, expected):
    serve(lambda _: httpx.Response(200, json=data))
    assert await releases.check_for_update() == expected


@pytest.mark.parametrize("status", [200, 302, 403, 404, 429, 503])
async def test_redirect_unavailable_or_invalid_response_is_quiet(serve, status):
    serve(lambda _: httpx.Response(status, content=b"<html>unavailable</html>"))
    assert await releases.check_for_update() is None


@pytest.mark.parametrize("error", [httpx.ConnectError("offline"), httpx.ReadTimeout("timeout")])
async def test_network_failures_are_quiet(serve, error):
    def offline(request):
        raise error

    serve(offline)
    assert await releases.check_for_update() is None


async def test_slow_connection_has_an_overall_deadline(serve, monkeypatch):
    async def slow(request):
        await asyncio.sleep(60)

    serve(slow)
    monkeypatch.setattr(releases, "_TIMEOUT", 0.01)
    assert await asyncio.wait_for(releases.check_for_update(), 1) is None
