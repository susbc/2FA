"""Tests for lock screen behavior."""

from unittest.mock import Mock

import pytest

from src.config import Config
from src.core.vault import Vault, VaultUnlockError
from src.ui.pages.lock import LockPage


class FakePage:
    def show_snack_bar(self, snack):
        pass


class FakeVault:
    def __init__(self):
        self.unlock_calls = 0

    def _load_meta(self):
        return {"exists": True}

    def unlock(self, password):
        self.unlock_calls += 1
        if self.unlock_calls <= Config.MAX_UNLOCK_ATTEMPTS:
            raise VaultUnlockError("bad password")
        return True


@pytest.mark.asyncio
async def test_unlock_attempts_are_allowed_again_after_delay(monkeypatch):
    monkeypatch.setattr(Config, "MAX_UNLOCK_ATTEMPTS", 2)
    monkeypatch.setattr(Config, "UNLOCK_DELAY_SECONDS", 30)

    now = [1000.0]
    monkeypatch.setattr("src.ui.pages.lock.time.monotonic", lambda: now[0])

    vault = FakeVault()
    page = LockPage(vault=vault, page=FakePage())
    page.update = lambda: None
    page._is_creating = False
    page._password_field.value = "wrong"

    await page._on_submit(None)
    await page._on_submit(None)
    await page._on_submit(None)
    assert vault.unlock_calls == 2

    now[0] += 31
    await page._on_submit(None)

    assert vault.unlock_calls == 3


async def test_create_requires_matching_nonblank_password_and_reopens(tmp_path):
    path = tmp_path / "vault.db"
    vault = Vault(path)
    unlock = Mock()
    page = LockPage(vault=vault, page=FakePage(), on_unlock=unlock)
    page.update = Mock()
    page.did_mount()
    assert page._is_creating and page._confirm_field.visible
    for password, confirmation in [
        ("", ""),
        ("short", "short"),
        (" " * 8, " " * 8),
        ("long enough", "does not match"),
    ]:
        page._password_field.value = password
        page._confirm_field.value = confirmation
        await page._on_submit(None)
        assert page._error_text.visible and vault._load_meta() is None
        unlock.assert_not_called()

    page._password_field.value = page._confirm_field.value = "valid password"
    await page._on_submit(None)
    unlock.assert_called_once()
    page.will_unmount()
    assert not page._password_field.value and not page._confirm_field.value
    await page._on_submit(None)
    unlock.assert_called_once()
    vault.lock()
    assert Vault(path).unlock("valid password")


async def test_storage_errors_hide_internal_details(tmp_path, monkeypatch):
    vault = Vault(tmp_path / "vault.db")
    page = LockPage(vault=vault, page=FakePage())
    page.update = Mock()
    failure = Mock(side_effect=OSError("private database location"))
    monkeypatch.setattr(vault, "_load_meta", failure)
    page.did_mount()
    assert "private" not in page._error_text.value and "read" in page._error_text.value
    monkeypatch.setattr(vault, "unlock", failure)
    page._password_field.value = "valid password"
    await page._on_submit(None)
    assert "private" not in page._error_text.value and "open" in page._error_text.value
    monkeypatch.setattr(vault, "create", failure)
    page._is_creating = True
    page._confirm_field.value = page._password_field.value
    await page._on_submit(None)
    assert "private" not in page._error_text.value and "create" in page._error_text.value
    assert not vault.is_unlocked
