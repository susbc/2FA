"""Exercise backup actions using local files and mocked native picker calls."""

import asyncio
from unittest.mock import AsyncMock

import flet as ft
import pytest

from src.core.otp import Algorithm, OTPAccount, OTPType
from src.core.vault import Vault
from src.ui.pages.backup import BackupPage
from src.utils.export_import import export_json

SECRET = "GEZDGNBVGY3TQOJQGEZDGNBVGY3TQOJQ"
ACCOUNT = OTPAccount("a", "Example", "test", SECRET, OTPType.HOTP, Algorithm.SHA256, 8, counter=7)
URI = f"otpauth://totp/Test:Name?secret={SECRET}"


class Page:
    web = False
    platform = ft.PagePlatform.MACOS

    def __init__(self):
        self.dialogs = []
        self.messages = []

    def show_dialog(self, dialog):
        dialog.open = True
        self.dialogs.append(dialog)

    def show_snack_bar(self, bar):
        self.messages.append(bar.content.value)

    def update(self):
        pass


@pytest.fixture
def backup(tmp_path):
    vault = Vault(tmp_path / "vault.db")
    vault.create("test-password")
    vault.add_account(ACCOUNT)
    return BackupPage(vault, Page())


async def _enter_password(view, password="synthetic-backup"):
    dialog = view.app_page.dialogs[-1]
    dialog.content.value = password
    await dialog.actions[-1].on_click(None)
    assert not dialog.content.value and not dialog.open


def _picker(monkeypatch, *, raw=None, path=None):
    files = [] if raw is None and path is None else [
        ft.FilePickerFile(id=0, name="backup", bytes=raw, path=path, size=len(raw or b""))
    ]
    pick = AsyncMock(return_value=files)
    monkeypatch.setattr(ft.FilePicker, "pick_files", pick)
    return pick


async def test_encrypted_backup_desktop_roundtrip(tmp_path, backup, monkeypatch):
    backup.vault.add_account(
        OTPAccount("b", "Other", "long period", SECRET, algorithm=Algorithm.SHA512, period=300)
    )
    dest = tmp_path / "backup.bin"
    save = AsyncMock(return_value=str(dest))
    monkeypatch.setattr(ft.FilePicker, "save_file", save)
    backup._export_encrypted(None)
    await _enter_password(backup)
    assert save.await_args.kwargs["src_bytes"] is None
    assert SECRET.encode() not in dest.read_bytes()
    assert "exported" in backup.app_page.messages[-1]

    restored = Vault(tmp_path / "restored.db")
    restored.create("different-password")
    view = BackupPage(restored, Page())
    picker = _picker(monkeypatch, path=str(dest))
    view._import_encrypted(None)
    await _enter_password(view, "wrong")
    assert "password" in view.app_page.messages[-1] and not restored.get_all_accounts()

    view._import_encrypted(None)
    await _enter_password(view)
    assert picker.await_args.kwargs["with_data"]
    assert not restored.get_all_accounts()
    confirm = view.app_page.dialogs[-1]
    assert "2 new" in confirm.content.value
    confirm.actions[-1].on_click(None)
    restored.lock()
    restored.unlock("different-password")
    result, totp = sorted(restored.get_all_accounts(), key=lambda item: item.issuer)
    assert (result.secret, result.algorithm, result.digits, result.counter, result.otp_type) == (
        SECRET, Algorithm.SHA256, 8, 7, OTPType.HOTP,
    )
    assert (totp.secret, totp.algorithm, totp.period, totp.otp_type) == (
        SECRET, Algorithm.SHA512, 300, OTPType.TOTP,
    )
    view = BackupPage(restored, Page())
    view._import_encrypted(None)
    await _enter_password(view)
    assert "2 duplicates" in view.app_page.messages[-1]
    assert len(restored.get_all_accounts()) == 2


async def test_empty_fields_and_late_submit_do_not_close_current_prompt(backup, monkeypatch):
    save = AsyncMock()
    monkeypatch.setattr(ft.FilePicker, "save_file", save)
    backup._export_encrypted(None)
    password = backup.app_page.dialogs[-1]
    await password.actions[-1].on_click(None)
    assert password.open and password.content.error
    password.actions[0].on_click(None)
    backup._import_uris(None)
    current = backup.app_page.dialogs[-1]
    current.actions[-1].on_click(None)
    assert current.open and current.content.error
    password.content.value = "late-event"
    await password.actions[-1].on_click(None)
    assert current.open and backup._dialog is current
    save.assert_not_awaited()


@pytest.mark.parametrize("web", [False, True])
async def test_native_save_provides_bytes(backup, web, monkeypatch):
    backup.app_page.platform = ft.PagePlatform.ANDROID
    backup.app_page.web = web
    save = AsyncMock(return_value=None if web else "content://downloads/backup")
    monkeypatch.setattr(ft.FilePicker, "save_file", save)
    backup._export_encrypted(None)
    await _enter_password(backup)
    data = save.await_args.kwargs["src_bytes"]
    assert backup.vault.decode_backup(data, "synthetic-backup")[0].secret == SECRET
    assert len(backup.app_page.messages) == 1


async def test_cancel_and_unreadable_file(backup, monkeypatch, tmp_path):
    monkeypatch.setattr(ft.FilePicker, "save_file", AsyncMock(return_value=None))
    backup._export_encrypted(None)
    await _enter_password(backup)
    _picker(monkeypatch)
    backup._import_encrypted(None)
    await _enter_password(backup)
    await backup._import_json_file(None)
    assert not backup.app_page.messages
    _picker(monkeypatch, path=str(tmp_path / "missing"))
    await backup._import_json_file(None)
    assert "Could not read" in backup.app_page.messages[-1]


async def test_failed_desktop_save_keeps_old_file(tmp_path, backup, monkeypatch):
    dest = tmp_path / "backup.bin"
    dest.write_bytes(b"previous")
    monkeypatch.setattr(ft.FilePicker, "save_file", AsyncMock(return_value=str(dest)))

    def fail(*args):
        raise OSError("unavailable")

    monkeypatch.setattr("src.ui.files.Path.replace", fail)
    backup._export_encrypted(None)
    await _enter_password(backup)
    assert "Could not save" in backup.app_page.messages[-1]
    assert dest.read_bytes() == b"previous"


async def test_json_preview_skip_duplicates_and_cancel(backup, monkeypatch):
    another = OTPAccount("b", "New", "user", SECRET)
    _picker(monkeypatch, raw=export_json([ACCOUNT, another]).encode(), path="content://test")
    await backup._import_json_file(None)
    dialog = backup.app_page.dialogs[-1]
    assert "1 new" in dialog.content.value and "1 duplicates" in dialog.content.value
    dialog.actions[0].on_click(None)
    assert not backup._pending
    assert len(backup.vault.get_all_accounts()) == 1
    await backup._import_json_file(None)
    backup.app_page.dialogs[-1].actions[-1].on_click(None)
    assert len(backup.vault.get_all_accounts()) == 2


def test_invalid_uri_line_cannot_save_partial_batch_or_leak_secrets(backup):
    backup._import_uris(None)
    dialog = backup.app_page.dialogs[-1]
    dialog.content.value = f"{URI}\n{URI}&period=0"
    dialog.actions[-1].on_click(None)
    assert dialog.open and "line 2" in dialog.content.error
    assert SECRET not in dialog.content.error
    assert len(backup.vault.get_all_accounts()) == 1
    dialog.content.value = URI
    dialog.actions[-1].on_click(None)
    dialog.on_dismiss(None)  # Late Flutter notification belongs to the first dialog.
    preview = backup.app_page.dialogs[-1]
    assert preview.open and backup._pending
    preview.actions[-1].on_click(None)
    assert len(backup.vault.get_all_accounts()) == 2


async def test_late_picker_cannot_import_after_relock(backup, monkeypatch):
    async def delayed_picker(*args, **kwargs):
        backup.vault.lock()
        backup.vault.unlock("test-password")
        return [ft.FilePickerFile(id=0, name="empty.json", size=2, bytes=b"[]")]

    monkeypatch.setattr(ft.FilePicker, "pick_files", delayed_picker)
    await backup._import_json_file(None)
    assert not backup.app_page.dialogs and not backup.app_page.messages


@pytest.mark.parametrize("action", ["_export_json", "_export_uris"])
async def test_plaintext_exports_need_consent_and_schedule_clear(backup, action, monkeypatch):
    clipboard = AsyncMock()
    monkeypatch.setattr(ft, "Clipboard", lambda: clipboard)
    getattr(backup, action)(None)
    first = backup.app_page.dialogs[-1]
    first.actions[0].on_click(None)
    await first.actions[1].on_click(None)
    clipboard.set.assert_not_awaited()
    getattr(backup, action)(None)
    await backup.app_page.dialogs[-1].actions[-1].on_click(None)
    clipboard.set.assert_awaited_once()
    assert SECRET in clipboard.set.await_args.args[0]
    task = backup.app_page._clipboard_clear_task
    task.cancel()
    await asyncio.gather(task, return_exceptions=True)
