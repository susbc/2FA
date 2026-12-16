"""Tests for the camera-scan flow on the Add Account page.

These exercise the Python side of the live-camera integration (dialog wiring +
detect handler) without a real camera; the native scanner is only active in
mobile builds.
"""

import flet as ft

from src.ui.pages import add_account as aa
from src.ui.pages.add_account import AddAccountPage

URI = "otpauth://totp/GitHub:user@example.com?secret=JBSWY3DPEHPK3PXP&issuer=GitHub"


class FakePage:
    platform = ft.PagePlatform.ANDROID
    web = False

    def __init__(self):
        self.overlay = []

    def show_dialog(self, dialog):
        self.overlay.append(dialog)
        dialog.open = True

    def update(self):
        self.overlay[:] = [d for d in self.overlay if d.open]


class FakeVault:
    is_unlocked = True
    session_id = 1

    def __init__(self):
        self.added = []

    def add_account(self, account):
        self.added.append(account)


def _make_page():
    vault = FakeVault()
    done = {"called": False}
    page = AddAccountPage(vault=vault, page=FakePage(), on_done=lambda: done.__setitem__("called", True))
    page.update = lambda: None  # control isn't attached to a real page
    return page, vault, done


def test_extension_is_importable():
    # Installed as an editable dependency for the build; must import cleanly.
    assert aa._HAS_CAMERA_SCANNER is True
    assert aa.FletQrScanner is not None


def test_scan_camera_opens_dialog_with_scanner():
    page, _, _ = _make_page()
    page._scan_camera(None)

    assert page.app_page.overlay, "a dialog should be added to the page overlay"
    dialog = page.app_page.overlay[-1]
    assert isinstance(dialog, ft.AlertDialog)
    assert dialog.open is True
    # The dialog content holds the native scanner control with our detect handler.
    scanner = dialog.content.content
    assert isinstance(scanner, aa.FletQrScanner)
    assert scanner.on_detect == page._on_qr_detected


def test_detect_valid_uri_adds_account_and_closes():
    page, vault, done = _make_page()
    page._scan_camera(None)

    event = type("E", (), {"data": URI})()
    page._on_qr_detected(event)

    assert len(vault.added) == 1
    assert vault.added[0].secret == "JBSWY3DPEHPK3PXP"
    assert done["called"] is True
    # Dialog closed after a successful scan.
    assert page._scan_dialog is None


def test_detect_non_otpauth_is_rejected():
    page, vault, _ = _make_page()
    page._scan_camera(None)

    event = type("E", (), {"data": "https://example.com"})()
    page._on_qr_detected(event)

    assert vault.added == []
    assert page._error_text.visible is True
    assert page._scan_dialog is None  # dialog still closed


def test_scan_camera_without_extension_shows_message(monkeypatch):
    # Simulate a plain desktop install where the extension is absent.
    monkeypatch.setattr(aa, "_HAS_CAMERA_SCANNER", False)
    page, _, _ = _make_page()
    page._scan_camera(None)
    # No scanner dialog is opened; a snackbar message is shown instead.
    assert not any(isinstance(o, ft.AlertDialog) for o in page.app_page.overlay)


def test_desktop_and_web_do_not_mount_a_mobile_scanner():
    page, _, _ = _make_page()
    page.app_page.platform = ft.PagePlatform.MACOS
    page._scan_camera(None)
    assert page._scan_dialog is None
    page.app_page.platform = ft.PagePlatform.ANDROID
    page.app_page.web = True
    page._scan_camera(None)
    assert page._scan_dialog is None


def test_manual_validation_and_hotp_start_counter():
    page, vault, _ = _make_page()
    page._secret_field.value = " jbsw y3dp ehpk3pxp "
    for period in ["0", "-10", "nan", ""]:
        page._period_field.value = period
        page._save_manual(None)
        assert not vault.added and page._error_text.visible
    page._type_dropdown.value = "hotp"
    page._type_changed(None)
    assert not page._period_field.visible and page._counter_field.visible
    page._counter_field.value = "7"
    page._save_manual(None)
    assert vault.added[0].counter == 7 and vault.added[0].secret == "JBSWY3DPEHPK3PXP"
    assert not page._secret_field.value


async def test_image_picker_uses_bytes_when_path_not_readable(monkeypatch):
    import base64
    from unittest.mock import AsyncMock

    from src.core.qr import generate_qr_data_uri

    png = base64.b64decode(generate_qr_data_uri(URI).split(",")[1])
    picked = ft.FilePickerFile(id=1, name="qr.png", path="content://picker/qr", size=len(png), bytes=png)
    picker = AsyncMock(return_value=[picked])
    monkeypatch.setattr(ft.FilePicker, "pick_files", picker)
    page, vault, done = _make_page()
    await page._pick_image(None)
    assert picker.await_args.kwargs["with_data"]
    assert vault.added[0].issuer == "GitHub" and done["called"]


async def test_late_image_result_cannot_cross_unlock_sessions(monkeypatch):
    page, vault, done = _make_page()

    async def pick(*args, **kwargs):
        vault.session_id += 1
        return [ft.FilePickerFile(id=1, name="qr.png", size=3, bytes=b"png")]

    monkeypatch.setattr(ft.FilePicker, "pick_files", pick)
    monkeypatch.setattr(aa, "scan_qr_from_bytes", lambda _: URI)
    await page._pick_image(None)
    assert not vault.added and not done["called"]


def test_late_and_duplicate_detections_are_ignored():
    page, vault, _ = _make_page()
    page._scan_camera(None)
    event = type("E", (), {"data": URI})()
    page._on_qr_detected(event)
    page._on_qr_detected(event)
    assert len(vault.added) == 1
    page._scan_camera(None)
    page.will_unmount()
    page._on_qr_detected(event)
    assert len(vault.added) == 1 and not page.app_page.overlay
