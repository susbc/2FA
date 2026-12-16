"""Exercise real Flet mounting and dismissal with an in-memory transport."""

import asyncio
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import flet as ft
import msgpack
import pytest
from flet.controls.base_control import BaseControl
from flet.messaging.connection import Connection
from flet.messaging.protocol import ClientAction, configure_encode_object_for_msgpack
from flet.messaging.session import Session

from src.config import Config
from src.core.otp import OTPAccount, OTPService, OTPType
from src.github.releases import RELEASES_URL
from src.ui.app import TwoFAApp
from src.ui.pages.lock import LockPage


@pytest.fixture
def release_check(monkeypatch):
    check = AsyncMock(return_value=None)
    monkeypatch.setattr("src.ui.app.check_for_update", check)
    return check


@pytest.fixture
async def locked_app(release_check):
    # Flet snapshots controls during serialization to track mounted children.
    connection = MagicMock(spec=Connection)
    connection.loop = asyncio.get_running_loop()
    encode = configure_encode_object_for_msgpack(BaseControl)
    connection.send_message.side_effect = lambda obj: msgpack.packb(obj, default=encode)
    session = Session(connection)
    msgpack.packb(session.get_page_patch(), default=encode)
    application = TwoFAApp(session.page)
    yield application
    application._show_lock()


@pytest.fixture
async def app(locked_app):
    application = locked_app
    application._vault.create("password123")
    for name, kind in (("One", OTPType.TOTP), ("Two", OTPType.TOTP), ("Three", OTPType.HOTP)):
        application._vault.add_account(
            OTPAccount(name, "Example", name, "JBSWY3DPEHPK3PXPJBSWY3DPEHPK3PXP", otp_type=kind)
        )
    application._on_vault_unlocked()
    return application


async def _login(app, password="password123"):
    lock = app._content.content
    lock._password_field.value = password
    if lock._is_creating:
        lock._confirm_field.value = password
    await app.page.session.dispatch_event(lock._submit_btn._i, "click", None)
    await asyncio.sleep(0)


async def test_update_once_on_create_and_each_successful_unlock(locked_app, release_check):
    app = locked_app
    release_check.assert_not_called()
    release_check.return_value = "1.10.0"
    await _login(app)
    release_check.assert_awaited_once_with()
    notice = app._update_notice
    assert notice.visible
    assert notice._versions.value == f"v{Config.APP_VERSION} → v1.10.0"
    with patch.object(ft.UrlLauncher, "launch_url", new_callable=AsyncMock) as launch:
        await app.page.session.dispatch_event(notice._view._i, "click", None)
        launch.assert_awaited_once_with(RELEASES_URL)
    await app.page.session.dispatch_event(notice._close._i, "click", None)
    app._show_settings()
    app._show_home()
    app._on_lifecycle_change(SimpleNamespace(state=ft.AppLifecycleState.RESUME))
    await asyncio.sleep(0)
    assert not notice.visible
    release_check.assert_awaited_once()
    app._show_lock()
    await _login(app, "wrong-password")
    assert not app._vault.is_unlocked
    release_check.assert_awaited_once()
    await _login(app)
    assert app._update_notice.visible and release_check.await_count == 2
    app._show_lock()
    release_check.return_value = None
    await _login(app)
    assert release_check.await_count == 3 and not app._update_notice.visible


async def test_slow_update_does_not_delay_login_or_extend_session(locked_app, release_check):
    app = locked_app
    ready = asyncio.Event()

    async def delayed():
        await ready.wait()
        return "2.0.0"

    release_check.side_effect = delayed
    await asyncio.wait_for(_login(app), timeout=3)
    assert app._vault.is_unlocked and app._content.content is app._home_page
    assert not app._update_notice.visible
    app._show_settings()
    app._last_activity -= Config.AUTO_LOCK_SECONDS + 1
    task = app._update_task
    ready.set()
    await task
    assert isinstance(app._content.content, LockPage)
    assert not app._update_notice.visible and app._update_task is None


@pytest.mark.parametrize("close", [False, True])
async def test_late_release_cannot_cross_sessions(locked_app, release_check, close):
    app = locked_app
    cancelled = asyncio.Event()

    async def slow():
        try:
            await asyncio.sleep(60)
        except asyncio.CancelledError:
            cancelled.set()
            return "9.9.9"

    release_check.side_effect = slow
    await _login(app)
    task = app._update_task
    if close:
        app._on_close(None)
    else:
        app._show_lock()
        release_check.side_effect = None
        await _login(app)
    await asyncio.wait_for(task, timeout=1)
    assert cancelled.is_set()
    assert app._update_task is None and not app._update_notice.visible


async def test_notice_actions_cannot_run_after_lock(locked_app, release_check):
    app = locked_app
    release_check.return_value = "2.0.0"
    await _login(app)
    old_notice = app._update_notice
    app._show_lock()
    await _login(app)
    with patch.object(ft.UrlLauncher, "launch_url", new_callable=AsyncMock) as launch:
        await old_notice._open_release(None)
        old_notice._dismiss(None)
        launch.assert_not_awaited()
    assert app._update_notice.visible


async def test_failed_browser_launch_shows_manual_release_link(locked_app, release_check):
    app = locked_app
    release_check.return_value = "2.0.0"
    await _login(app)
    with patch.object(ft.UrlLauncher, "launch_url", side_effect=OSError("no browser")):
        await app._update_notice._open_release(None)
    assert RELEASES_URL in app.page._dialogs.controls[-1].content.value
    assert app._update_notice.visible


async def test_home_fab_floats_above_native_navigation_and_both_hide_on_lock(app):
    page = app.page
    session = page.session
    assert page.navigation_bar is app._nav_bar
    assert page.floating_action_button is app._fab
    assert page.floating_action_button_location == ft.FloatingActionButtonLocation.END_FLOAT

    await session.dispatch_event(app._fab._i, "click", None)
    assert app._content.content is app._add_page and page.floating_action_button is None
    assert page.navigation_bar is app._nav_bar
    for index in (2, 0):
        session.apply_patch(app._nav_bar._i, {"selected_index": index})
        await session.dispatch_event(app._nav_bar._i, "change", None)
        assert app._current_index == index
        assert page.floating_action_button is (app._fab if index == 0 else None)

    app._show_lock()
    assert page.navigation_bar is None and page.floating_action_button is None
    assert app._nav_bar._i not in session.index and app._fab._i not in session.index
    lock = app._content.content
    lock._password_field.value = "password123"
    await session.dispatch_event(lock._submit_btn._i, "click", None)
    assert page.navigation_bar is app._nav_bar and page.navigation_bar.selected_index == 0
    assert page.floating_action_button is app._fab
    assert app._content.content is app._home_page


async def test_timeout_closes_dialog_and_stops_old_callbacks(app, monkeypatch):
    copy = AsyncMock()
    monkeypatch.setattr("src.ui.pages.home.copy_to_clipboard", copy)
    home = app._home_page
    card = home._cards["One"]
    card._handle_long_press(None)
    menu = app.page._dialogs.controls[-1]
    assert menu.open
    home._on_search(None)
    tasks = [home._refresh_task, home._search_task, app._auto_lock_task]

    app._last_activity -= Config.AUTO_LOCK_SECONDS + 1
    app.page.on_app_lifecycle_state_change(SimpleNamespace(state=ft.AppLifecycleState.RESUME))
    await asyncio.sleep(0)
    assert all(task.cancelled() for task in tasks)
    assert not app._vault.is_unlocked
    assert isinstance(app._content.content, LockPage)
    assert app._home_page is None and not home._cards
    assert menu in app.page._dialogs.controls and not menu.open

    lock = app._content.content
    lock._password_field.value = "password123"
    await lock._on_submit(None)
    assert app._vault.is_unlocked and not lock._password_field.value
    await card._handle_tap(None)
    copy.assert_not_awaited()
    await app._home_page._cards["One"]._handle_tap(None)
    copy.assert_awaited_once()


async def test_security_preferences_apply_independently_and_restart_timer(app):
    app._show_settings()
    settings = app._settings_page
    original = app._auto_lock_task
    settings._auto_lock_dropdown.value = "0"
    settings._clipboard_clear_dropdown.value = "10"
    settings._github_client_id.value = "not-saved-yet"
    settings._save_security_settings(None)
    await asyncio.sleep(0)
    assert original.cancelled() and app._auto_lock_task is None
    assert Config.GITHUB_CLIENT_ID == ""
    assert Config.CLIPBOARD_CLEAR_SECONDS == 10

    settings._auto_lock_dropdown.value = "60"
    settings._save_github_settings(None)
    assert Config.GITHUB_CLIENT_ID == "not-saved-yet" and Config.AUTO_LOCK_SECONDS == 0
    settings._save_security_settings(None)
    assert Config.AUTO_LOCK_SECONDS == 60 and not app._auto_lock_task.done()


async def test_change_password_validation_and_cleanup(app):
    app._show_settings()
    settings = app._settings_page
    settings._change_password(None)
    dialog = app.page._dialogs.controls[-1]
    current, new, confirm, error = dialog.content.controls
    submit = dialog.actions[-1].on_click
    current.value = "password123"
    new.value = confirm.value = "short"
    submit(None)
    assert dialog.open and error.visible and "8" in error.value
    new.value = "new-password"
    submit(None)
    assert dialog.open and "match" in error.value
    confirm.value = new.value
    current.value = "wrong"
    submit(None)
    assert dialog.open and "password" in error.value.lower()
    current.value = "password123"
    submit(None)
    assert dialog in app.page._dialogs.controls and not dialog.open
    assert not any(field.value for field in (current, new, confirm))
    assert settings._can_edit()


async def test_only_explicit_next_code_advances_hotp(app, monkeypatch):
    copy = AsyncMock()
    monkeypatch.setattr("src.ui.pages.home.copy_to_clipboard", copy)
    card = app._home_page._cards["Three"]
    await card._handle_tap(None)
    copy.assert_awaited_once()
    assert app._vault.get_account("Three").counter == 0
    card._next_button.on_click(None)
    assert app._vault.get_account("Three").counter == card.account.counter == 1
    assert card._code_text.value.replace(" ", "") == OTPService.generate_for_account(card.account)
    app._show_lock()
    card._next_button.on_click(None)
    assert card.account.counter == 1


async def test_refresh_only_recomputes_changed_period_and_batches_updates(app):
    home = app._home_page
    home._refresh_cards(60)
    with (
        patch.object(OTPService, "generate_for_account", wraps=OTPService.generate_for_account) as otp,
        patch.object(home._account_list, "update") as update,
    ):
        home._refresh_cards(61)
        otp.assert_not_called()
        update.assert_called_once()
        home._refresh_cards(90)
        assert otp.call_count == 2 and update.call_count == 2


async def test_search_filters_existing_cards_and_preserves_warning(app):
    home = app._home_page
    previous_card = home._cards["One"]
    with patch.object(app._vault, "get_display_accounts") as read:
        home._invalid_count = 1
        home._search_field.value = "T"
        home._on_search(None)
        superseded = home._search_task
        home._search_field.value = "one"
        home._on_search(None)
        await home._search_task
        assert superseded.cancelled()
        assert home._visible_totp == [previous_card]
        assert "1 invalid" in home._account_list.controls[0].value
        home._search_field.value = ""
        home._render_accounts()
        assert len(home._visible_totp) == 2
        read.assert_not_called()


async def test_close_discards_credentials_and_shutdown_tasks(app):
    home = app._home_page
    home._on_search(None)
    clipboard_task = asyncio.create_task(asyncio.sleep(60))
    app.page._clipboard_clear_task = clipboard_task
    tasks = [home._refresh_task, home._search_task, app._auto_lock_task, clipboard_task]
    app.page.on_close(None)
    await asyncio.sleep(0)
    assert all(task.cancelled() for task in tasks)
    assert not app._vault.is_unlocked and not home._cards


async def test_activity_only_renews_unexpired_session(app):
    app._last_activity -= 10
    before = app._last_activity
    app._on_pointer_activity(None)
    assert app._last_activity > before
    app._last_activity -= Config.AUTO_LOCK_SECONDS + 1
    app._on_keyboard_event(None)
    assert not app._vault.is_unlocked


async def test_lock_discards_password_dialog_values(app):
    app._show_settings()
    app._settings_page._change_password(None)
    dialog = app.page._dialogs.controls[-1]
    current, new, confirm, _ = dialog.content.controls
    current.value = new.value = confirm.value = "password123"
    app._show_lock()
    assert not any(field.value for field in (current, new, confirm))
    assert dialog in app.page._dialogs.controls and not dialog.open


async def test_settings_plaintext_export_requires_confirmation(app, monkeypatch):
    copy = AsyncMock()
    monkeypatch.setattr("src.ui.pages.backup.copy_to_clipboard", copy)
    app._show_settings()
    app._settings_page._export_uris(None)
    dialog = app.page._dialogs.controls[-1]
    copy.assert_not_awaited()
    assert "URI" in dialog.title.value and dialog.open
    app._show_lock()
    await dialog.actions[-1].on_click(None)
    copy.assert_not_awaited()


async def test_resume_counts_sleep_when_monotonic_clock_was_paused(app):
    app._last_activity_wall -= Config.AUTO_LOCK_SECONDS + 1
    app.page.on_app_lifecycle_state_change(SimpleNamespace(state=ft.AppLifecycleState.RESUME))
    assert not app._vault.is_unlocked


async def test_delayed_menu_dismissal_does_not_close_delete_prompt(app):
    home = app._home_page
    home._cards["One"]._handle_long_press(None)
    sheet = app.page._dialogs.controls[-1]
    copy, delete = [c for c in sheet.content.content.controls if isinstance(c, ft.ListTile)]
    delete.on_click(None)
    confirm = app.page._dialogs.controls[-1]
    assert not sheet.open and confirm.open and home._dialog is confirm
    await app.page.session.dispatch_event(sheet._i, "dismiss", None)
    assert sheet not in app.page._dialogs.controls
    await copy.on_click(None)
    assert confirm.open and home._dialog is confirm
    confirm.actions[0].on_click(None)
    assert not confirm.open
    assert app._vault.get_account("One") is not None


async def test_delayed_password_dismissal_preserves_new_fields(app):
    app._show_settings()
    settings = app._settings_page
    settings._change_password(None)
    first = app.page._dialogs.controls[-1]
    first.actions[0].on_click(None)
    assert not first.open
    settings._change_password(None)
    current = app.page._dialogs.controls[-1]
    current.content.controls[0].value = "password123"
    await app.page.session.dispatch_event(first._i, "dismiss", None)
    first.actions[0].on_click(None)
    assert current.open and current.content.controls[0].value == "password123"
    assert first not in app.page._dialogs.controls
    assert settings._password_dialog is current


async def test_lock_erases_backup_password_and_discards_late_submit(app):
    app._show_backup()
    backup = app._backup_page
    backup._export_encrypted(None)
    dialog = app.page._dialogs.controls[-1]
    dialog.content.value = "backup-password"
    app._show_lock()
    assert dialog in app.page._dialogs.controls and not dialog.open
    assert not dialog.content.value
    assert not backup._pending and backup._dialog is None and app._backup_page is None
    with patch.object(backup, "_save_backup") as save:
        await dialog.actions[-1].on_click(None)
        save.assert_not_awaited()


async def test_lock_erases_account_form_and_discards_late_save(app):
    app._show_add_page()
    add = app._add_page
    add._secret_field.value = "JBSWY3DPEHPK3PXPJBSWY3DPEHPK3PXP"
    add._uri_field.value = f"otpauth://totp/Sample?secret={add._secret_field.value}"
    app._show_lock()
    assert app._add_page is None
    assert not add._secret_field.value and not add._uri_field.value
    with patch.object(app._vault, "add_account") as save:
        add._save_manual(None)
        add._import_uri(None)
        save.assert_not_called()


@pytest.mark.parametrize("source", ["settings", "backup"])
async def test_expired_export_confirmation_locks_before_read(app, source):
    if source == "settings":
        app._show_settings()
        app._settings_page._export_uris(None)
    else:
        app._show_backup()
        app._backup_page._export_json(None)
    dialog = app.page._dialogs.controls[-1]
    app._last_activity -= Config.AUTO_LOCK_SECONDS + 1
    with (
        patch.object(app._vault, "get_all_accounts") as read,
        patch("src.ui.pages.backup.copy_to_clipboard") as copy,
    ):
        await dialog.actions[-1].on_click(None)
        assert not app._vault.is_unlocked and not dialog.open
        read.assert_not_called()
        copy.assert_not_awaited()


@pytest.mark.parametrize("source", ["add_account", "backup"])
async def test_expired_file_picker_result_is_discarded(app, source):
    async def late_file(*args):
        app._last_activity -= Config.AUTO_LOCK_SECONDS + 1
        return b"late"

    with (
        patch(f"src.ui.pages.{source}.pick_bytes", late_file),
        patch("src.ui.pages.add_account.scan_qr_from_bytes") as scan,
        patch("src.ui.pages.backup.import_json") as decode,
    ):
        if source == "add_account":
            app._show_add_page()
            await app._add_page._pick_image(None)
        else:
            app._show_backup()
            await app._backup_page._import_json_file(None)
        assert isinstance(app._content.content, LockPage) and not app._vault.is_unlocked
        scan.assert_not_called()
        decode.assert_not_called()


@pytest.mark.parametrize("save", [False, True])
async def test_password_action_closes_only_its_dialog_below_a_late_snack_bar(app, save):
    session = app.page.session
    app._nav_bar.selected_index = 2
    await session.dispatch_event(app._nav_bar._i, "change", None)
    button = next(
        c for c in session.index.values()
        if isinstance(c, ft.Button) and c.content == "Change Master Password"
    )
    await session.dispatch_event(button._i, "click", None)
    dialog = app._settings_page._password_dialog
    old, new, confirm, _ = dialog.content.controls
    old.value = "password123"
    new.value = confirm.value = "updated-password"

    # An earlier clipboard operation may finish after this prompt appears.
    notice = ft.SnackBar(content=ft.Text("Copied to clipboard"))
    app.page.show_dialog(notice)
    action = dialog.actions[-1 if save else 0]
    await session.dispatch_event(action._i, "click", None)
    assert not dialog.open and notice.open
    assert not any(field.value for field in (old, new, confirm))
    assert app._settings_page._password_dialog is None
    await session.dispatch_event(dialog._i, "dismiss", None)
    assert dialog not in app.page._dialogs.controls and notice.open


async def test_account_actions_target_their_own_dialog_under_a_late_snack_bar(app):
    session = app.page.session
    card = app._home_page._cards["One"]
    await session.dispatch_event(card._i, "long_press_start", None)
    menu = app._home_page._dialog
    delete = next(
        c for c in menu.content.content.controls
        if isinstance(c, ft.ListTile) and c.title.value == "Delete"
    )
    notice = ft.SnackBar(content=ft.Text("Copied to clipboard"))
    app.page.show_dialog(notice)
    await session.dispatch_event(delete._i, "click", None)
    confirm = app._home_page._dialog
    assert not menu.open and confirm.open and notice.open
    await session.dispatch_event(menu._i, "dismiss", None)
    second = ft.SnackBar(content=ft.Text("Copied again"))
    app.page.show_dialog(second)
    await session.dispatch_event(confirm.actions[0]._i, "click", None)
    assert not confirm.open and second.open
    assert app._vault.get_account("One") is not None


async def test_android_file_picker_roundtrip_through_flet_services(app):
    """Run the real FilePicker and substitute just the mobile platform reply."""
    session = app.page.session
    session.attach_connection(session.connection)
    app.page.platform = ft.PagePlatform.ANDROID
    app._show_backup()
    backup = app._backup_page
    with patch.object(session, "invoke_method", return_value="content://backup") as invoke:
        backup._export_encrypted(None)
        dialog = app.page._dialogs.controls[-1]
        dialog.content.value = "sample-password"
        await session.dispatch_event(dialog.actions[-1]._i, "click", None)
        invoke.assert_awaited_once()
        _, method, arguments, _ = invoke.await_args.args
        assert method == "save_file"
        payload = arguments["src_bytes"]
        assert isinstance(payload, bytes) and payload

        invoke.return_value = [
            dict(id=0, name="backup.bin", path="content://backup", size=len(payload), bytes=list(payload))
        ]
        backup._import_encrypted(None)
        dialog = app.page._dialogs.controls[-1]
        dialog.content.value = "sample-password"
        await session.dispatch_event(dialog.actions[-1]._i, "click", None)
        _, method, arguments, _ = invoke.await_args.args
        assert method == "pick_files" and arguments["with_data"]
        assert "3 duplicates" in app.page._dialogs.controls[-1].content.value
        assert len(app._vault.get_all_accounts()) == 3


async def test_tap_copies_and_clears_using_real_flet_service(app):
    session = app.page.session
    session.attach_connection(session.connection)
    card = app._home_page._cards["One"]
    Config.CLIPBOARD_CLEAR_SECONDS = 0.001
    with patch.object(session, "invoke_method") as invoke:
        async def reply(control_id, method, args, timeout):
            if method == "get":
                return invoke.await_args_list[0].args[2]["data"]

        invoke.side_effect = reply
        await session.dispatch_event(card._i, "tap", None)
        await app.page._clipboard_clear_task
        assert [call.args[1] for call in invoke.await_args_list] == ["set", "get", "set"]
        assert len(invoke.await_args_list[0].args[2]["data"]) == 6
        assert invoke.await_args_list[-1].args[2] == {"data": ""}


@pytest.fixture
async def author_session(app):
    """Use Flet's real controls and picker with only the Android reply mocked."""
    session = app.page.session
    session.attach_connection(session.connection)
    app.page.platform = ft.PagePlatform.ANDROID
    app._show_settings()
    card = app._settings_page._author_card
    assert isinstance(card._sponsor_tile, ft.ListTile)
    assert isinstance(card._contact_tile, ft.ListTile)
    with patch.object(session, "invoke_method", return_value="content://saved") as platform:
        yield session, card, platform
    # Flet forwards exceptions from dispatch_event to the client instead of raising.
    assert not any(
        call.args[0].action == ClientAction.SESSION_CRASHED
        for call in session.connection.send_message.call_args_list
    )


def _author_image(dialog):
    assert isinstance(dialog, ft.AlertDialog) and dialog.open
    assert isinstance(dialog.content, ft.Column)
    image, = [c for c in dialog.content.controls if isinstance(c, ft.Image)]
    return image.src


async def _select_payment(session, dialog, method):
    selector, = [c for c in dialog.content.controls if isinstance(c, ft.SegmentedButton)]
    session.apply_patch(selector._i, {"selected": [method]})
    await session.dispatch_event(selector._i, "change", [method])
    assert selector.selected == [method]


async def test_author_logo_appears_in_settings_and_on_lock_screen(app, author_session):
    session, _, _ = author_session
    logo_path = Path(__file__).parents[1] / "assets" / "icon.png"
    assert await asyncio.to_thread(logo_path.is_file)

    def mounted_logos():
        return {
            control._i for control in session.index.values()
            if isinstance(control, ft.Image) and control.src == "icon.png"
        }

    settings_logos = mounted_logos()
    assert settings_logos
    app._show_lock()
    assert mounted_logos() - settings_logos


async def test_author_switches_payment_images_and_keeps_contact_separate(author_session):
    session, card, platform = author_session
    await session.dispatch_event(card._sponsor_tile._i, "click", None)
    sponsor = card._dialog
    assert _author_image(sponsor) == "support/wechat-pay.jpg"
    selector, = [c for c in sponsor.content.controls if isinstance(c, ft.SegmentedButton)]
    assert selector.selected == ["wechat"]
    await _select_payment(session, sponsor, "alipay")
    assert _author_image(sponsor) == "support/alipay.jpg"
    await _select_payment(session, sponsor, "wechat")
    assert _author_image(sponsor) == "support/wechat-pay.jpg"

    await session.dispatch_event(sponsor.actions[0]._i, "click", None)
    assert not sponsor.open
    await session.dispatch_event(card._contact_tile._i, "click", None)
    contact = card._dialog
    assert _author_image(contact) == "support/wechat-contact.jpg"
    assert not any(isinstance(c, ft.SegmentedButton) for c in contact.content.controls)

    # Flutter can deliver callbacks from the closing sheet after the next one opens.
    await session.dispatch_event(sponsor.actions[1]._i, "click", None)
    await session.dispatch_event(sponsor.actions[0]._i, "click", None)
    await session.dispatch_event(sponsor._i, "dismiss", None)
    assert card._dialog is contact and contact.open
    await session.dispatch_event(contact.actions[0]._i, "click", None)
    await session.dispatch_event(contact._i, "dismiss", None)
    assert card._dialog is None and not contact.open
    platform.assert_not_awaited()


async def test_author_expired_save_locks_before_opening_picker(app, author_session):
    session, card, platform = author_session
    await session.dispatch_event(card._sponsor_tile._i, "click", None)
    dialog = card._dialog
    app._last_activity -= Config.AUTO_LOCK_SECONDS + 1
    await session.dispatch_event(dialog.actions[1]._i, "click", None)
    platform.assert_not_awaited()
    assert isinstance(app._content.content, LockPage)
    assert not dialog.open and card._dialog is None


@pytest.mark.parametrize(
    ("choice", "image_path"),
    [
        ("wechat", "support/wechat-pay.jpg"),
        ("alipay", "support/alipay.jpg"),
        ("contact", "support/wechat-contact.jpg"),
    ],
)
async def test_android_author_save_uses_original_image(author_session, choice, image_path):
    session, card, platform = author_session
    tile = card._contact_tile if choice == "contact" else card._sponsor_tile
    await session.dispatch_event(tile._i, "click", None)
    dialog = card._dialog
    if choice == "alipay":
        await _select_payment(session, dialog, choice)
    assert _author_image(dialog) == image_path
    await session.dispatch_event(dialog.actions[1]._i, "click", None)
    platform.assert_awaited_once()
    _, method, args, _ = platform.await_args.args
    assert method == "save_file"
    original = Path(__file__).parents[1] / "assets" / image_path
    assert args["src_bytes"] == await asyncio.to_thread(original.read_bytes)


async def test_author_cancelled_save_keeps_contact_open_for_retry(author_session):
    session, card, platform = author_session
    platform.return_value = None
    await session.dispatch_event(card._contact_tile._i, "click", None)
    dialog = card._dialog
    await session.dispatch_event(dialog.actions[1]._i, "click", None)
    platform.assert_awaited_once()
    assert card._dialog is dialog and dialog.open and not dialog.actions[1].disabled
    assert not any(isinstance(d, ft.SnackBar) and d.open for d in session.page._dialogs.controls)


async def test_author_lock_dismisses_dialog_and_invalidates_old_actions(app, author_session):
    session, card, platform = author_session
    await session.dispatch_event(card._contact_tile._i, "click", None)
    old = card._dialog
    assert old.open
    app._last_activity -= Config.AUTO_LOCK_SECONDS + 1
    await session.dispatch_event(app.page._i, "app_lifecycle_state_change", {"state": "resume"})
    lock = app._content.content
    assert isinstance(lock, LockPage) and not app._vault.is_unlocked
    assert not old.open and card._dialog is None
    await session.dispatch_event(old.actions[1]._i, "click", None)
    lock._password_field.value = "password123"
    await session.dispatch_event(lock._submit_btn._i, "click", None)
    assert app._vault.is_unlocked
    app._show_settings()
    current = app._settings_page._author_card
    await session.dispatch_event(current._sponsor_tile._i, "click", None)
    await session.dispatch_event(old.actions[1]._i, "click", None)
    await session.dispatch_event(old._i, "dismiss", None)
    assert _author_image(current._dialog) == "support/wechat-pay.jpg"
    platform.assert_not_awaited()


async def test_author_save_finishing_after_lock_does_not_notify(app, author_session):
    session, card, platform = author_session
    opened = asyncio.Event()
    finish = asyncio.Event()

    async def delayed_save(control_id, method, args, timeout):
        assert method == "save_file"
        opened.set()
        await finish.wait()
        return "content://saved"

    platform.side_effect = delayed_save
    await session.dispatch_event(card._sponsor_tile._i, "click", None)
    dialog = card._dialog
    pending = asyncio.create_task(session.dispatch_event(dialog.actions[1]._i, "click", None))
    try:
        await asyncio.wait_for(opened.wait(), timeout=3)
        app._show_lock()
    finally:
        finish.set()
        await pending
    assert not dialog.open and card._dialog is None
    assert not any(d.open for d in app.page._dialogs.controls)
    assert isinstance(app._content.content, LockPage)


async def test_author_save_error_allows_retry_with_a_different_code(author_session):
    session, card, platform = author_session
    platform.side_effect = OSError("private storage details")
    await session.dispatch_event(card._sponsor_tile._i, "click", None)
    dialog = card._dialog
    await session.dispatch_event(dialog.actions[1]._i, "click", None)
    notice = session.page._dialogs.controls[-1]
    assert isinstance(notice, ft.SnackBar) and "private" not in notice.content.value
    assert not dialog.actions[1].disabled
    await _select_payment(session, dialog, "alipay")
    assert _author_image(dialog) == "support/alipay.jpg"
    assert not dialog.content.controls[0].disabled
    await session.dispatch_event(dialog.actions[0]._i, "click", None)
    assert not dialog.open and notice.open


async def test_author_desktop_saves_original_to_selected_path(author_session, tmp_path):
    session, card, platform = author_session
    session.page.platform = ft.PagePlatform.MACOS
    dest = tmp_path / "chosen.jpg"
    platform.return_value = str(dest)
    await session.dispatch_event(card._contact_tile._i, "click", None)
    await session.dispatch_event(card._dialog.actions[1]._i, "click", None)
    assert platform.await_args.args[2]["src_bytes"] is None
    source = Config.get_assets_dir() / "support/wechat-contact.jpg"
    assert await asyncio.to_thread(dest.read_bytes) == await asyncio.to_thread(source.read_bytes)
