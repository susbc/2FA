"""GitHub UI tests using synthetic accounts and an in-memory HTTP transport."""

import asyncio
from unittest.mock import AsyncMock, Mock

import flet as ft
import httpx
import pytest

from src.core.otp import OTPAccount, OTPType
from src.github.api import GitHubUser
from src.ui.components.github_card import GitHubCard
from src.ui.pages import github
from src.ui.pages.github import GitHubPage


@pytest.fixture
def page():
    vault = Mock(is_unlocked=True, session_id=1)
    vault.get_github_connection.return_value = None
    vault.get_display_accounts.return_value = ([], 0)
    p = GitHubPage(vault, Mock(), "client")
    p.update = Mock()
    yield p
    p.will_unmount()


async def test_authorization_renders_local_cards_and_fetches_profile_once(page, monkeypatch):
    requests = []

    def handle(request):
        requests.append(request.url.path)
        if request.url.path == "/login/device/code":
            return httpx.Response(
                200,
                json={
                    "device_code": "device",
                    "user_code": "user-code",
                    "interval": 0,
                    "expires_in": 60,
                    "verification_uri": "https://github.com/login/device",
                },
            )
        if request.url.path == "/login/oauth/access_token":
            return httpx.Response(200, json={"access_token": "mock-token"})
        assert request.url.path == "/user"
        return httpx.Response(
            200,
            json={
                "login": "authorized",
                "id": 1,
                "two_factor_authentication": False,
            },
        )

    client = httpx.AsyncClient
    monkeypatch.setattr(httpx, "AsyncClient", lambda: client(transport=httpx.MockTransport(handle)))
    account = OTPAccount("1", "GitHub", "local", "JBSWY3DPEHPK3PXPJBSWY3DPEHPK3PXP", is_github=True)
    hotp = OTPAccount("2", "GitHub", "counter", account.secret, OTPType.HOTP, is_github=True)
    page.vault.get_display_accounts.return_value = ([account, hotp], 1)
    page.did_mount()
    await page._connection_task
    page._start_device_flow(None)
    task = page._connection_task
    page._start_device_flow(None)
    assert page._connection_task is task
    await task

    assert requests == ["/login/device/code", "/login/oauth/access_token", "/user"]
    page.vault.save_github_connection.assert_called_once_with(
        "authorized", "mock-token", expected_session_id=1
    )
    assert page._profile.value == "authorized"
    assert page._connection_status.value == "2FA disabled"
    assert page._connected_section.visible
    message, card = page._accounts_list.controls
    assert "Skipped 1" in message.value
    assert isinstance(card, GitHubCard) and card.account.name == "local"

    copy = AsyncMock()
    launch = AsyncMock()
    monkeypatch.setattr(github, "copy_to_clipboard", copy)
    monkeypatch.setattr(ft.UrlLauncher, "launch_url", launch)
    await card._handle_copy(None)
    copy.assert_awaited_once_with(page.app_page, card._code_text.value.replace(" ", ""))
    await card._handle_login(None)
    launch.assert_awaited_once_with("https://github.com/login")
    await page._open_device_page(None)
    launch.assert_awaited_with("https://github.com/login/device")

    refresh = page._refresh_task
    page._disconnect(None)
    await asyncio.gather(refresh, return_exceptions=True)
    assert refresh.cancelled()
    assert not page._accounts_list.controls
    page.vault.clear_github_connection.assert_called_once()


@pytest.mark.parametrize("status, text", [(True, "2FA enabled"), (None, "2FA status unavailable")])
async def test_restore_indicates_status_only_on_authorized_profile(page, status, text):
    page.vault.get_github_connection.return_value = {"token": "token"}
    user = GitHubUser("user", None, None, "", status, 1)
    page._api.get_user_async = AsyncMock(return_value=user)
    page.did_mount()
    await page._connection_task
    assert page._connection_status.value == text
    assert page._connected_section.visible
    page._api.get_user_async.assert_awaited_once_with("token")
    page.vault.save_github_connection.assert_not_called()


async def test_request_failure_is_visible_and_sanitized(page, caplog):
    page.vault.get_github_connection.return_value = {"token": "token"}
    page._api.get_user_async = AsyncMock(side_effect=RuntimeError("private response"))
    page.did_mount()
    await page._connection_task
    assert page._login_section.visible and "Could not verify" in page._status_text.value
    assert "private response" not in page._status_text.value + caplog.text
    assert page._forget_connection.visible
    page._forget_connection.on_click(None)
    page.vault.clear_github_connection.assert_called_once()
    assert not page._forget_connection.visible


async def test_unmount_cancels_polling_and_clears_device_code(page, monkeypatch):
    started = asyncio.Event()

    async def poll(device):
        started.set()
        await asyncio.Event().wait()

    oauth = Mock()
    oauth.device_flow_start_async = AsyncMock(return_value=Mock(user_code="code"))
    oauth.device_flow_poll_async = poll
    monkeypatch.setattr(github, "GitHubOAuth", lambda _: oauth)
    page.did_mount()
    await page._connection_task
    page._start_device_flow(None)
    task = page._connection_task
    await asyncio.wait_for(started.wait(), timeout=1)
    assert page._device_code_text.value == "code"
    page.will_unmount()
    with pytest.raises(asyncio.CancelledError):
        await task
    assert page._device_code_text.value == ""
    page.vault.save_github_connection.assert_not_called()


async def test_relock_before_response_prevents_save(page, monkeypatch):
    oauth = Mock()
    oauth.device_flow_start_async = AsyncMock(return_value=Mock(user_code="code"))
    oauth.device_flow_poll_async = AsyncMock(return_value=Mock(access_token="token"))
    monkeypatch.setattr(github, "GitHubOAuth", lambda _: oauth)

    async def fetch_user(token):
        page.vault.session_id += 1
        return GitHubUser("user", None, None, "", True, 1)

    page._api.get_user_async = fetch_user
    page.did_mount()
    await page._connection_task
    page._start_device_flow(None)
    await page._connection_task
    page.vault.save_github_connection.assert_not_called()
    assert not page._connected_section.visible


def test_card_refresh_at_time_step_boundary(monkeypatch):
    account = OTPAccount("1", "GitHub", "local", "JBSWY3DPEHPK3PXPJBSWY3DPEHPK3PXP", period=60)
    monkeypatch.setattr(
        "src.ui.components.github_card.time", Mock(time=Mock(side_effect=[1, 59, 60]))
    )
    generate = Mock(side_effect=["123456", "789012"])
    monkeypatch.setattr("src.ui.components.github_card.OTPService.generate_for_account", generate)
    card = GitHubCard(account, AsyncMock(), AsyncMock())
    assert not card.refresh()
    assert card._code_text.value == "123 456"
    assert card.refresh()
    assert card._code_text.value == "789 012"
    assert generate.call_count == 2


async def test_idle_session_cannot_copy_or_disconnect(page, monkeypatch):
    page.vault.get_github_connection.return_value = {"token": "token"}
    page._api.get_user_async = AsyncMock(return_value=GitHubUser("user", None, None, "", True, 1))
    page._on_activity = Mock(return_value=False)
    copy = AsyncMock()
    monkeypatch.setattr(github, "copy_to_clipboard", copy)
    page.did_mount()
    await page._connection_task
    page._on_activity.assert_not_called()

    await page._copy("test")
    page._disconnect(None)
    copy.assert_not_awaited()
    page.vault.clear_github_connection.assert_not_called()
