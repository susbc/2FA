"""GitHub integration page.

Design: gradient header, card-based login / device-code / connected
sections with colourful icon badges and pill buttons.
"""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Callable

import flet as ft

from src.core.otp import OTPType
from src.core.vault import Vault
from src.github.api import GitHubAPI, GitHubUser
from src.github.oauth import GitHubOAuth
from src.ui.components.github_card import GitHubCard
from src.ui.flet_compat import (
    border_all,
    button,
    padding_all,
    show_snack_bar,
)
from src.ui.theme import BRAND_GRADIENT
from src.utils.clipboard import copy_to_clipboard


class GitHubPage(ft.Column):
    """GitHub integration page."""

    def __init__(
        self,
        vault: Vault,
        page: ft.Page,
        client_id: str = "",
        on_activity: Callable[[], bool] | None = None,
    ):
        super().__init__()
        self.vault = vault
        self.app_page = page
        self._client_id = client_id
        self._on_activity = on_activity
        self._api = GitHubAPI()
        self._session_id = vault.session_id
        self._mounted = False
        self._connection_task: asyncio.Task | None = None
        self._refresh_task: asyncio.Task | None = None
        self._connection_status = ft.Text("", size=13, weight=ft.FontWeight.W_600)
        self._profile = ft.Text("", size=16, weight=ft.FontWeight.W_700)
        self._profile_detail = ft.Text("", size=13)
        self._avatar = ft.CircleAvatar(content=ft.Text(""), radius=22)

        self._status_text = ft.Text("", size=14, text_align=ft.TextAlign.CENTER)

        self._forget_connection = ft.TextButton(
            "Remove saved connection", on_click=self._disconnect, visible=False
        )

        # -- Login section ------------------------------------------------
        self._login_section = ft.Column(
            controls=[
                ft.Container(
                    content=ft.Icon(ft.Icons.CODE, size=40, color=ft.Colors.WHITE),
                    width=80,
                    height=80,
                    border_radius=24,
                    gradient=ft.LinearGradient(
                        begin=ft.Alignment.TOP_LEFT,
                        end=ft.Alignment.BOTTOM_RIGHT,
                        colors=["#24292E", "#586069"],
                    ),
                    alignment=ft.Alignment.CENTER,
                    shadow=[
                        ft.BoxShadow(
                            spread_radius=0,
                            blur_radius=16,
                            color=ft.Colors.with_opacity(0.3, "#24292E"),
                            offset=ft.Offset(0, 6),
                        ),
                    ],
                ),
                ft.Container(height=8),
                ft.Text(
                    "Connect to GitHub",
                    size=20,
                    weight=ft.FontWeight.W_700,
                    text_align=ft.TextAlign.CENTER,
                ),
                ft.Text(
                    "Connect to check your GitHub 2FA status.\nLocal codes are also available on Home.",
                    size=14,
                    color=ft.Colors.with_opacity(0.55, ft.Colors.ON_SURFACE),
                    text_align=ft.TextAlign.CENTER,
                ),
                self._status_text,
                self._forget_connection,
                ft.Container(
                    content=ft.Row(
                        controls=[
                            ft.Icon(ft.Icons.LOGIN, size=18, color=ft.Colors.WHITE),
                            ft.Text(
                                "Connect GitHub",
                                weight=ft.FontWeight.W_700,
                                color=ft.Colors.WHITE,
                            ),
                        ],
                        alignment=ft.MainAxisAlignment.CENTER,
                        spacing=8,
                    ),
                    gradient=ft.LinearGradient(
                        begin=ft.Alignment.CENTER_LEFT,
                        end=ft.Alignment.CENTER_RIGHT,
                        colors=["#24292E", "#586069"],
                    ),
                    border_radius=14,
                    padding=padding_all(14),
                    ink=True,
                    on_click=self._start_device_flow,
                    shadow=[
                        ft.BoxShadow(
                            spread_radius=0,
                            blur_radius=12,
                            color=ft.Colors.with_opacity(0.25, "#24292E"),
                            offset=ft.Offset(0, 4),
                        ),
                    ],
                ),
            ],
            horizontal_alignment=ft.CrossAxisAlignment.CENTER,
            alignment=ft.MainAxisAlignment.CENTER,
            spacing=16,
            expand=True,
            scroll=ft.ScrollMode.AUTO,
        )

        # -- Device code section ------------------------------------------
        self._device_code_text = ft.Text(
            "",
            size=32,
            weight=ft.FontWeight.BOLD,
            font_family="monospace",
            text_align=ft.TextAlign.CENTER,
            color="#6366F1",
        )
        self._device_code_section = ft.Column(
            controls=[
                ft.Text(
                    "Enter this code on GitHub:",
                    size=16,
                    weight=ft.FontWeight.W_600,
                ),
                ft.Container(
                    content=self._device_code_text,
                    bgcolor=ft.Colors.with_opacity(0.06, ft.Colors.PRIMARY),
                    border_radius=16,
                    padding=padding_all(20),
                    alignment=ft.Alignment.CENTER,
                    border=border_all(1, ft.Colors.with_opacity(0.12, "#6366F1")),
                ),
                button(
                    "Open GitHub",
                    icon=ft.Icons.OPEN_IN_BROWSER,
                    on_click=self._open_device_page,
                    style=ft.ButtonStyle(
                        shape=ft.RoundedRectangleBorder(radius=12),
                    ),
                ),
                ft.ProgressRing(width=24, height=24, color="#6366F1"),
                ft.TextButton("Cancel", on_click=self._cancel_flow),
                ft.Text(
                    "Waiting for authorization...",
                    size=14,
                    color=ft.Colors.with_opacity(0.55, ft.Colors.ON_SURFACE),
                ),
            ],
            horizontal_alignment=ft.CrossAxisAlignment.CENTER,
            alignment=ft.MainAxisAlignment.CENTER,
            spacing=16,
            visible=False,
        )

        # -- Connected section --------------------------------------------
        self._accounts_list = ft.ListView(spacing=12, expand=True)
        self._connected_section = ft.Column(
            controls=[
                ft.Row(
                    controls=[
                        self._avatar,
                        ft.Column(
                            controls=[self._profile, self._profile_detail, self._connection_status],
                            spacing=2,
                            expand=True,
                        ),
                        ft.OutlinedButton(
                            "Disconnect",
                            on_click=self._disconnect,
                            style=ft.ButtonStyle(
                                shape=ft.RoundedRectangleBorder(radius=12),
                                color=ft.Colors.RED,
                            ),
                        ),
                    ],
                    alignment=ft.MainAxisAlignment.START,
                    vertical_alignment=ft.CrossAxisAlignment.CENTER,
                ),
                ft.Container(height=4),
                ft.Container(
                    height=1,
                    bgcolor=ft.Colors.with_opacity(0.06, ft.Colors.ON_SURFACE),
                ),
                ft.Text(
                    "Local GitHub TOTP accounts",
                    size=16,
                    weight=ft.FontWeight.W_700,
                ),
                self._accounts_list,
            ],
            visible=False,
            expand=True,
        )

        self.expand = True
        self.controls = [
            ft.Container(
                content=ft.Row(
                    controls=[
                        ft.Column(
                            controls=[
                                ft.Text(
                                    "GitHub",
                                    size=22,
                                    weight=ft.FontWeight.W_800,
                                    color=ft.Colors.WHITE,
                                ),
                                ft.Text(
                                    "Security integration",
                                    size=12,
                                    color=ft.Colors.with_opacity(0.8, ft.Colors.WHITE),
                                ),
                            ],
                            spacing=2,
                            expand=True,
                        ),
                        ft.Container(
                            content=ft.Icon(ft.Icons.CODE, size=22, color=ft.Colors.WHITE),
                            width=38,
                            height=38,
                            border_radius=12,
                            bgcolor=ft.Colors.with_opacity(0.2, ft.Colors.WHITE),
                            alignment=ft.Alignment.CENTER,
                        ),
                    ],
                    vertical_alignment=ft.CrossAxisAlignment.CENTER,
                ),
                padding=ft.Padding(16, 16, 16, 16),
                gradient=BRAND_GRADIENT,
                border_radius=ft.BorderRadius(0, 0, 20, 20),
            ),
            self._login_section,
            self._device_code_section,
            self._connected_section,
        ]

    def did_mount(self) -> None:
        self._mounted = True
        if self._active():
            self._connection_task = asyncio.create_task(self._connect(restore=True))

    def will_unmount(self) -> None:
        self._mounted = False
        self._stop_tasks()
        self._clear_connection_ui()

    def _active(self) -> bool:
        return (
            self._mounted and self.vault.is_unlocked and self.vault.session_id == self._session_id
        )

    def _allow_action(self) -> bool:
        """Only a user gesture may extend the idle timeout."""
        return self._active() and (self._on_activity is None or self._on_activity())

    def _stop_tasks(self) -> None:
        for task in (self._connection_task, self._refresh_task):
            if task:
                task.cancel()
        self._connection_task = self._refresh_task = None

    def _clear_connection_ui(self) -> None:
        self._device_code_text.value = ""
        self._accounts_list.controls.clear()
        self._profile.value = self._profile_detail.value = self._connection_status.value = ""
        self._avatar.foreground_image_src = None
        self._avatar.content = ft.Text("")
        self._login_section.visible = True
        self._device_code_section.visible = self._connected_section.visible = False
        self._status_text.value = ""
        self._forget_connection.visible = False

    def _cancel_flow(self, e) -> None:
        if self._active():
            self._stop_tasks()
            self._clear_connection_ui()
            self.update()

    def _start_device_flow(self, e) -> None:
        if not self._allow_action() or self._connection_task:
            return
        if not self._client_id:
            self._status_text.value = "GitHub Client ID not configured. Set it in Settings."
            self._status_text.color = ft.Colors.RED
            self.update()
            return
        self._forget_connection.visible = False
        self._connection_task = asyncio.create_task(self._connect(restore=False))

    async def _connect(self, *, restore: bool) -> None:
        """Own all HTTP requests in one cancellable task for this unlock session."""
        try:
            if not self._active():
                return
            if restore:
                connection = self.vault.get_github_connection()
                if not connection:
                    return
                token = connection["token"]
                self._status_text.value = "Checking connection..."
            else:
                self._status_text.value = "Starting authorization..."
            self._status_text.color = "#6366F1"
            self.update()
            if not restore:
                oauth = GitHubOAuth(self._client_id)
                device = await oauth.device_flow_start_async()
                if not self._current_request():
                    return
                self._login_section.visible = False
                self._device_code_section.visible = True
                self._device_code_text.value = device.user_code
                self.update()
                token = (await oauth.device_flow_poll_async(device)).access_token
                if not self._current_request():
                    return

            user = await self._api.get_user_async(token)
            if not self._current_request():
                return
            if not restore:
                self.vault.save_github_connection(
                    user.login, token, expected_session_id=self._session_id
                )
            self._show_connected(user)
        except Exception as exc:
            # HTTP and vault errors may contain credentials. Never log response bodies.
            logging.warning("GitHub connection failed (%s)", type(exc).__name__)
            if self._current_request():
                self._clear_connection_ui()
                self._forget_connection.visible = restore
                self._status_text.value = (
                    "Could not verify the GitHub connection. Check your network or reconnect."
                    if restore
                    else "GitHub authorization failed. Check the Client ID and try again."
                )
                self._status_text.color = ft.Colors.RED
                self.update()
        finally:
            if self._connection_task is asyncio.current_task():
                self._connection_task = None

    def _current_request(self) -> bool:
        return self._active() and self._connection_task is asyncio.current_task()

    def _show_connected(self, user: GitHubUser) -> None:
        self._avatar.foreground_image_src = user.avatar_url or None
        self._avatar.content = ft.Text(user.login[:1].upper())
        self._profile.value = user.login
        self._profile_detail.value = user.name or user.email or ""
        self._connection_status.value = {
            True: "2FA enabled",
            False: "2FA disabled",
            None: "2FA status unavailable",
        }[user.two_factor_enabled]
        self._device_code_text.value = ""
        self._login_section.visible = self._device_code_section.visible = False
        self._connected_section.visible = True
        accounts, invalid = self.vault.get_display_accounts()
        cards = [
            GitHubCard(account=account, on_copy=self._copy, on_login=self._open_login)
            for account in accounts
            if account.is_github and account.otp_type == OTPType.TOTP
        ]
        self._accounts_list.controls.clear()
        if invalid:
            self._accounts_list.controls.append(
                ft.Text(f"Skipped {invalid} unreadable vault entries.", color=ft.Colors.ORANGE)
            )
        if cards:
            self._accounts_list.controls.extend(cards)
        else:
            self._accounts_list.controls.append(
                ft.Text("No local GitHub TOTP accounts. Add one from Home.")
            )
        self.update()
        if cards:
            self._refresh_task = asyncio.create_task(self._refresh_codes(cards))

    async def _refresh_codes(self, cards: list[GitHubCard]) -> None:
        while self._active():
            await asyncio.sleep(1)
            if not self._active():
                return
            changed = False
            for card in cards:
                if card.refresh():
                    changed = True
            if changed:
                self._accounts_list.update()

    async def _copy(self, code: str) -> None:
        if self._connected_section.visible and self._allow_action():
            await copy_to_clipboard(self.app_page, code)

    async def _open_device_page(self, e) -> None:
        await self._launch("https://github.com/login/device")

    async def _open_login(self) -> None:
        await self._launch("https://github.com/login")

    async def _launch(self, url: str) -> None:
        if not self._allow_action():
            return
        try:
            await ft.UrlLauncher().launch_url(url)
        except Exception:
            if self._active():
                show_snack_bar(self.app_page, ft.SnackBar(content=ft.Text(f"Open {url} manually.")))

    def _disconnect(self, e) -> None:
        if not self._allow_action():
            return
        try:
            self.vault.clear_github_connection()
        except Exception as exc:
            logging.warning("GitHub disconnect failed (%s)", type(exc).__name__)
            show_snack_bar(
                self.app_page, ft.SnackBar(content=ft.Text("Could not remove GitHub connection."))
            )
            return
        self._cancel_flow(e)
