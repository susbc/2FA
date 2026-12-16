"""Main Flet application with page routing.

Design: brand-gradient FAB, tinted navigation bar indicator,
smooth AnimatedSwitcher transitions between pages.
"""

from __future__ import annotations

import asyncio
import time

import flet as ft

from src.config import Config
from src.core.vault import Vault
from src.github.releases import check_for_update
from src.ui.components.update_notice import UpdateNotice
from src.ui.flet_compat import set_window_size
from src.ui.pages.add_account import AddAccountPage
from src.ui.pages.backup import BackupPage
from src.ui.pages.github import GitHubPage
from src.ui.pages.home import HomePage
from src.ui.pages.lock import LockPage
from src.ui.pages.settings import SettingsPage
from src.ui.theme import get_theme


class TwoFAApp:
    """Main application class managing navigation and state.

    Flow:
    1. App starts -> Lock screen
    2. User unlocks -> Home page with OTP accounts
    3. Bottom navigation: Home | GitHub | Settings
    """

    def __init__(self, page: ft.Page):
        self.page = page
        Config.load_settings()
        self._vault = Vault(Config.get_db_path())

        page.title = Config.APP_NAME
        page.theme = get_theme()
        page.theme_mode = ft.ThemeMode.SYSTEM
        set_window_size(page, 400, 800)
        page.padding = 0

        # Navigation
        self._current_index = 0
        self._last_activity = time.monotonic()
        self._last_activity_wall = time.time()
        self._auto_lock_task: asyncio.Task | None = None
        self._update_task: asyncio.Task | None = None
        self._update_notice: UpdateNotice | None = None
        self._previous_keyboard_handler = page.on_keyboard_event
        page.on_keyboard_event = self._on_keyboard_event
        page.on_app_lifecycle_state_change = self._on_lifecycle_change
        page.on_close = self._on_close

        # Pages (lazy init)
        self._home_page: HomePage | None = None
        self._github_page: GitHubPage | None = None
        self._settings_page: SettingsPage | None = None
        self._backup_page: BackupPage | None = None
        self._add_page: AddAccountPage | None = None

        # Content area with fade transition — expand=True is required so
        # child pages (Columns with expand) receive bounded height from
        # the parent; without it ListViews can't scroll.
        self._content = ft.AnimatedSwitcher(
            content=ft.Container(),
            transition=ft.AnimatedSwitcherTransition.FADE,
            duration=250,
            expand=True,
        )

        # The root view reserves space for its navigation bar when placing
        # a floating button. A bar inside the content would be covered by it.
        page.floating_action_button_location = ft.FloatingActionButtonLocation.END_FLOAT
        self._nav_bar = ft.NavigationBar(
            selected_index=0,
            on_change=self._on_nav_change,
            destinations=[
                ft.NavigationBarDestination(
                    icon=ft.Icons.HOME_OUTLINED,
                    selected_icon=ft.Icons.HOME,
                    label="Home",
                ),
                ft.NavigationBarDestination(
                    icon=ft.Icons.CODE_OUTLINED,
                    selected_icon=ft.Icons.CODE,
                    label="GitHub",
                ),
                ft.NavigationBarDestination(
                    icon=ft.Icons.SETTINGS_OUTLINED,
                    selected_icon=ft.Icons.SETTINGS,
                    label="Settings",
                ),
            ],
            indicator_color="#6366F1",
            indicator_shape=ft.RoundedRectangleBorder(radius=16),
            bgcolor=ft.Colors.with_opacity(0.03, ft.Colors.ON_SURFACE),
            elevation=0,
            label_behavior=ft.NavigationBarLabelBehavior.ALWAYS_SHOW,
        )

        # FAB - indigo rounded with glow
        self._fab = ft.FloatingActionButton(
            icon=ft.Icons.ADD,
            on_click=self._show_add_page,
            bgcolor="#6366F1",
            foreground_color=ft.Colors.WHITE,
            shape=ft.RoundedRectangleBorder(radius=16),
            elevation=6,
        )

        self._show_lock()

    def _clear_session(self) -> None:
        self._stop_auto_lock()
        if self._update_task:
            if self._update_task is not asyncio.current_task():
                self._update_task.cancel()
            self._update_task = None
        if self._update_notice:
            self._update_notice.visible = False
        if self._vault.is_unlocked:
            self._vault.lock()
        self._home_page = None
        self._github_page = None
        self._settings_page = None
        self._backup_page = None
        self._add_page = None
        self.page.navigation_bar = None
        self.page.floating_action_button = None

    def _on_close(self, e) -> None:
        # Closing a Flet session does not unmount the controls it owns.
        self._clear_session()
        self._content.content.will_unmount()
        self._content.content = ft.Container()
        task = getattr(self.page, "_clipboard_clear_task", None)
        if task:
            task.cancel()
            self.page._clipboard_clear_task = None

    def _show_lock(self) -> None:
        self._clear_session()
        # Keep closing dialogs mounted until Flutter acknowledges dismissal.
        # pop_dialog sends open=False separately for each dialog and snack bar.
        pop_dialog = getattr(self.page, "pop_dialog", None)
        if pop_dialog:
            while isinstance(pop_dialog(), ft.DialogControl):
                pass

        lock_page = LockPage(
            vault=self._vault,
            page=self.page,
            on_unlock=self._on_vault_unlocked,
        )

        self._content.content = lock_page
        self._update_notice = UpdateNotice(self.page, self._record_activity)
        self.page.controls.clear()
        self.page.add(
            ft.SafeArea(
                content=ft.GestureDetector(
                    content=ft.Column([self._update_notice, self._content], spacing=0, expand=True),
                    on_tap_down=self._on_pointer_activity,
                    on_scroll=self._on_pointer_activity,
                    exclude_from_semantics=True,
                    expand=True,
                ),
                expand=True,
            ),
        )
        self.page.update()

    def _on_vault_unlocked(self) -> None:
        if not self._vault.is_unlocked or not isinstance(self._content.content, LockPage):
            return
        self.page.navigation_bar = self._nav_bar
        self._reset_auto_lock()
        self._show_home()
        self._update_task = asyncio.create_task(self._check_release(self._vault.session_id))

    async def _check_release(self, session_id: int) -> None:
        try:
            version = await check_for_update()
            if (
                version
                and self._update_task is asyncio.current_task()
                and self._vault.session_id == session_id
                and not self._lock_if_expired()
                and self._update_notice is not None
            ):
                self._update_notice.show_version(version)
        finally:
            if self._update_task is asyncio.current_task():
                self._update_task = None

    def _show_home(self) -> None:
        if not self._record_activity():
            return
        self._current_index = 0
        self._nav_bar.selected_index = 0
        self.page.floating_action_button = self._fab

        self._home_page = HomePage(
            vault=self._vault,
            page=self.page,
            on_add=self._show_add_page,
            on_activity=self._record_activity,
        )

        self._content.content = self._home_page
        self.page.update()

    def _show_github(self) -> None:
        if not self._record_activity():
            return
        self._current_index = 1
        self.page.floating_action_button = None

        self._github_page = GitHubPage(
            vault=self._vault,
            page=self.page,
            client_id=Config.GITHUB_CLIENT_ID,
            on_activity=self._record_activity,
        )

        self._content.content = self._github_page
        self.page.update()

    def _show_settings(self) -> None:
        if not self._record_activity():
            return
        self._current_index = 2
        self.page.floating_action_button = None

        self._settings_page = SettingsPage(
            vault=self._vault,
            page=self.page,
            on_backup=self._show_backup,
            on_restore=self._show_backup,
            on_security_saved=self._reset_auto_lock,
            on_activity=self._record_activity,
        )

        self._content.content = self._settings_page
        self.page.update()

    def _show_backup(self) -> None:
        if not self._record_activity():
            return
        self._backup_page = BackupPage(
            vault=self._vault,
            page=self.page,
            can_continue=lambda: not self._lock_if_expired(),
        )

        self._content.content = self._backup_page
        self.page.update()

    def _show_add_page(self, e=None) -> None:
        if not self._record_activity():
            return
        self.page.floating_action_button = None

        def _on_done():
            if self._content.content is add_page:
                self._show_home()

        add_page = AddAccountPage(
            vault=self._vault,
            page=self.page,
            on_done=_on_done,
            can_continue=lambda: not self._lock_if_expired(),
        )

        self._add_page = add_page
        self._content.content = add_page
        self.page.update()

    def _on_nav_change(self, e) -> None:
        index = e.control.selected_index
        if index == 0:
            self._show_home()
        elif index == 1:
            self._show_github()
        elif index == 2:
            self._show_settings()

    def _lock_if_expired(self, *, resumed: bool = False) -> bool:
        timeout = Config.AUTO_LOCK_SECONDS
        if isinstance(self._content.content, LockPage):
            return not self._vault.is_unlocked
        elapsed = time.monotonic() - self._last_activity
        if resumed:
            # Some platforms pause the monotonic clock during deep sleep.
            elapsed = max(elapsed, time.time() - self._last_activity_wall)
        # A different process may have rotated the key since the last read.
        if not self._vault.is_unlocked or (timeout > 0 and elapsed >= timeout):
            self._show_lock()
            return True
        return False

    def _record_activity(self) -> bool:
        if self._lock_if_expired():
            return False
        self._last_activity = time.monotonic()
        self._last_activity_wall = time.time()
        return True

    def _on_pointer_activity(self, e) -> None:
        self._record_activity()

    def _on_lifecycle_change(self, e) -> None:
        if e.state == ft.AppLifecycleState.RESUME:
            self._lock_if_expired(resumed=True)

    def _reset_auto_lock(self) -> None:
        self._last_activity = time.monotonic()
        self._last_activity_wall = time.time()
        self._start_auto_lock()

    def _on_keyboard_event(self, e) -> None:
        self._record_activity()
        if self._previous_keyboard_handler:
            self._previous_keyboard_handler(e)

    def _start_auto_lock(self) -> None:
        self._stop_auto_lock()
        if not self._vault.is_unlocked or Config.AUTO_LOCK_SECONDS <= 0:
            return

        async def _auto_lock_loop():
            while True:
                await asyncio.sleep(1)
                if self._lock_if_expired():
                    return

        self._auto_lock_task = asyncio.create_task(_auto_lock_loop())

    def _stop_auto_lock(self) -> None:
        if self._auto_lock_task:
            if self._auto_lock_task is not asyncio.current_task():
                self._auto_lock_task.cancel()
            self._auto_lock_task = None
