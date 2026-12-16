"""Home page - Account list with live OTP codes.

Design: a gradient header bar with app title + search,
a lively empty-state illustration, and colour-coded group headers.
"""

from __future__ import annotations

import asyncio
import time
from collections.abc import Callable

import flet as ft

from src.core.otp import OTPAccount, OTPService, OTPType
from src.core.vault import Vault
from src.ui.components.otp_card import OTPCard
from src.ui.flet_compat import padding_all, padding_only, padding_symmetric, show_snack_bar
from src.ui.theme import BRAND_GRADIENT, get_color_for_issuer
from src.utils.clipboard import copy_to_clipboard


class HomePage(ft.Column):
    """Home page displaying all OTP accounts with live codes."""

    def __init__(
        self,
        vault: Vault,
        page: ft.Page,
        on_add: Callable | None = None,
        on_activity: Callable[[], bool] | None = None,
    ):
        super().__init__()
        self.vault = vault
        self.app_page = page
        self._on_add = on_add
        self._on_activity = on_activity
        self._mounted = True
        self._session_id = vault.session_id
        self._dialog: ft.DialogControl | None = None
        self._invalid_count = 0
        self._visible_totp: list[OTPCard] = []
        self._search_task: asyncio.Task | None = None
        self._cards: dict[str, OTPCard] = {}
        self._refresh_task: asyncio.Task | None = None

        # Search bar
        self._search_field = ft.TextField(
            hint_text="Search accounts...",
            prefix_icon=ft.Icons.SEARCH,
            border_radius=14,
            content_padding=padding_symmetric(horizontal=16, vertical=12),
            on_change=self._on_search,
            dense=True,
            filled=True,
            fill_color=ft.Colors.with_opacity(0.06, ft.Colors.PRIMARY),
            focused_border_color="#6366F1",
            border_color=ft.Colors.with_opacity(0.08, ft.Colors.ON_SURFACE),
        )

        # Account list
        self._account_list = ft.ListView(
            spacing=10,
            # Let the final code and timer scroll clear of the floating add button.
            padding=padding_only(bottom=80),
            expand=True,
            auto_scroll=False,
        )

        # Empty state — lively illustration
        self._empty_state = ft.Column(
            controls=[
                ft.Stack(
                    controls=[
                        ft.Container(
                            width=80,
                            height=80,
                            border_radius=40,
                            gradient=ft.LinearGradient(
                                begin=ft.Alignment.TOP_LEFT,
                                end=ft.Alignment.BOTTOM_RIGHT,
                                colors=[
                                    ft.Colors.with_opacity(0.2, "#6366F1"),
                                    ft.Colors.with_opacity(0.05, "#6366F1"),
                                ],
                            ),
                        ),
                        ft.Container(
                            width=60,
                            height=60,
                            border_radius=30,
                            gradient=ft.LinearGradient(
                                begin=ft.Alignment.TOP_LEFT,
                                end=ft.Alignment.BOTTOM_RIGHT,
                                colors=[
                                    ft.Colors.with_opacity(0.25, "#06B6D4"),
                                    ft.Colors.with_opacity(0.05, "#06B6D4"),
                                ],
                            ),
                            offset=ft.Offset(0.5, 0.4),
                        ),
                        ft.Container(
                            content=ft.Icon(
                                ft.Icons.KEY,
                                size=32,
                                color=ft.Colors.with_opacity(0.5, "#6366F1"),
                            ),
                            alignment=ft.Alignment.CENTER,
                            width=80,
                            height=80,
                        ),
                    ],
                    width=120,
                    height=100,
                ),
                ft.Text(
                    "No accounts yet",
                    size=18,
                    weight=ft.FontWeight.W_700,
                    text_align=ft.TextAlign.CENTER,
                ),
                ft.Text(
                    "Tap + to add your first 2FA account",
                    size=14,
                    color=ft.Colors.with_opacity(0.5, ft.Colors.ON_SURFACE),
                    text_align=ft.TextAlign.CENTER,
                ),
            ],
            horizontal_alignment=ft.CrossAxisAlignment.CENTER,
            alignment=ft.MainAxisAlignment.CENTER,
            spacing=12,
        )

        self.expand = True
        self.controls = [
            # Gradient header
            ft.Container(
                content=ft.Column(
                    controls=[
                        ft.Row(
                            controls=[
                                ft.Column(
                                    controls=[
                                        ft.Text(
                                            "2FA Authenticator",
                                            size=20,
                                            weight=ft.FontWeight.W_800,
                                            color=ft.Colors.WHITE,
                                        ),
                                        ft.Text(
                                            "Your secure vault",
                                            size=12,
                                            color=ft.Colors.with_opacity(
                                                0.8, ft.Colors.WHITE
                                            ),
                                        ),
                                    ],
                                    spacing=2,
                                    expand=True,
                                ),
                                ft.Container(
                                    content=ft.Icon(
                                        ft.Icons.SHIELD,
                                        size=22,
                                        color=ft.Colors.WHITE,
                                    ),
                                    width=38,
                                    height=38,
                                    border_radius=12,
                                    bgcolor=ft.Colors.with_opacity(
                                        0.2, ft.Colors.WHITE
                                    ),
                                    alignment=ft.Alignment.CENTER,
                                ),
                            ],
                            alignment=ft.MainAxisAlignment.START,
                            vertical_alignment=ft.CrossAxisAlignment.CENTER,
                        ),
                        ft.Container(height=12),
                        self._search_field,
                    ],
                    spacing=0,
                ),
                padding=ft.Padding(16, 16, 16, 16),
                gradient=BRAND_GRADIENT,
                border_radius=ft.BorderRadius(0, 0, 20, 20),
            ),
            self._account_list,
        ]

    def did_mount(self):
        self.refresh_accounts()
        self._start_refresh()

    def will_unmount(self):
        self._mounted = False
        self._dialog = None
        for task in (self._search_task, self._refresh_task):
            if task is not None:
                task.cancel()
        self._search_task = self._refresh_task = None
        self._visible_totp.clear()
        self._cards.clear()
        self._account_list.controls.clear()

    def _active(self) -> bool:
        return (
            self._mounted
            and self.vault.is_unlocked
            and self.vault.session_id == self._session_id
        )

    def _can_interact(self, account: OTPAccount | None = None) -> bool:
        if not self._active():
            return False
        if account is not None:
            card = self._cards.get(account.id)
            if card is None or card.account is not account:
                return False
        return self._on_activity is None or self._on_activity()

    def refresh_accounts(self) -> None:
        if not self._active():
            return
        accounts, self._invalid_count = self.vault.get_display_accounts()
        self._cards = {
            account.id: OTPCard(
                account=account,
                on_copy=self._copy_account,
                on_long_press=self._show_account_options,
                on_advance=self._advance_hotp,
            )
            for account in accounts
        }
        self._render_accounts()

    def _render_accounts(self) -> None:
        self._visible_totp.clear()
        self._account_list.controls.clear()

        if self._invalid_count:
            self._account_list.controls.append(
                ft.Text(
                    f"Could not display {self._invalid_count} invalid account(s). "
                    "Your saved data is unchanged.",
                    color=ft.Colors.ORANGE,
                )
            )

        query = (self._search_field.value or "").strip().casefold()
        accounts = [card.account for card in self._cards.values()]
        if query:
            accounts = [
                a for a in accounts
                if query in a.issuer.casefold()
                or query in a.name.casefold()
                or query in (a.notes or "").casefold()
            ]

        if not accounts:
            if query:
                self._account_list.controls.append(ft.Text("No matching accounts"))
            elif not self._invalid_count:
                self._account_list.controls.append(self._empty_state)
            self.update()
            return

        # Group by issuer
        groups: dict[str, list[OTPAccount]] = {}
        for acc in accounts:
            key = acc.group or acc.issuer or "Other"
            groups.setdefault(key, []).append(acc)

        for group_name, group_accounts in groups.items():
            group_color = get_color_for_issuer(group_name)
            self._account_list.controls.append(
                ft.Container(
                    content=ft.Row(
                        controls=[
                            ft.Container(
                                width=8,
                                height=8,
                                border_radius=4,
                                bgcolor=group_color,
                            ),
                            ft.Text(
                                group_name,
                                size=12,
                                weight=ft.FontWeight.W_700,
                                color=group_color,
                            ),
                            ft.Container(
                                content=ft.Text(
                                    str(len(group_accounts)),
                                    size=10,
                                    weight=ft.FontWeight.BOLD,
                                    color=group_color,
                                ),
                                bgcolor=ft.Colors.with_opacity(0.1, group_color),
                                border_radius=8,
                                padding=padding_symmetric(
                                    horizontal=6, vertical=2
                                ),
                            ),
                        ],
                        spacing=6,
                        alignment=ft.MainAxisAlignment.START,
                        vertical_alignment=ft.CrossAxisAlignment.CENTER,
                    ),
                    padding=padding_only(left=12, top=10, bottom=4),
                )
            )

            for acc in group_accounts:
                card = self._cards[acc.id]
                if acc.otp_type == OTPType.TOTP:
                    card.refresh()
                    self._visible_totp.append(card)
                self._account_list.controls.append(card)

        self.update()

    def _on_search(self, e) -> None:
        if not self._can_interact():
            return
        if self._search_task:
            self._search_task.cancel()

        async def _filter():
            await asyncio.sleep(0.15)
            if self._active():
                self._render_accounts()

        self._search_task = asyncio.create_task(_filter())

    def _refresh_cards(self, now: int) -> None:
        if self._active() and self._visible_totp:
            for card in self._visible_totp:
                card.refresh(now)
            self._account_list.update()

    def _start_refresh(self) -> None:
        async def _refresh_loop():
            while self._active():
                await asyncio.sleep(1 - time.time() % 1)
                self._refresh_cards(int(time.time()))

        self._refresh_task = asyncio.create_task(_refresh_loop())

    async def _copy_account(self, account: OTPAccount) -> None:
        if self._can_interact(account):
            await copy_to_clipboard(self.app_page, OTPService.generate_for_account(account))

    def _advance_hotp(self, account: OTPAccount) -> None:
        if account.otp_type != OTPType.HOTP or not self._can_interact(account):
            return
        try:
            account.counter = self.vault.advance_hotp(account.id, account.counter)
        except Exception:
            show_snack_bar(
                self.app_page,
                ft.SnackBar(content=ft.Text("Could not advance the code. Please reload.")),
            )
            return
        card = self._cards[account.id]
        card.refresh()
        card.update()

    def _show_dialog(self, dialog: ft.DialogControl) -> None:
        def _dismissed(e):
            # A previous sheet can finish closing after its confirmation opens.
            if self._dialog is dialog:
                self._dialog = None

        self._dialog = dialog
        dialog.on_dismiss = _dismissed
        self.app_page.show_dialog(dialog)

    def _close_dialog(self, dialog: ft.DialogControl) -> bool:
        if self._dialog is not dialog or not dialog.open or not self._can_interact():
            return False
        self._dialog = None
        # A snack bar from an earlier asynchronous copy may now be on top.
        dialog.open = False
        dialog.update()
        return True

    def _show_account_options(self, account: OTPAccount) -> None:
        if self._dialog is not None or not self._can_interact(account):
            return
        issuer_color = get_color_for_issuer(account.issuer)
        account_id = account.id

        def _delete(e):
            if self._close_dialog(bottom_sheet) and account_id in self._cards:
                self._confirm_delete(self._cards[account_id].account)

        async def _copy(e):
            if self._close_dialog(bottom_sheet) and account_id in self._cards:
                await self._copy_account(self._cards[account_id].account)

        bottom_sheet = ft.BottomSheet(
            content=ft.Container(
                content=ft.Column(
                    controls=[
                        ft.Row(
                            controls=[
                                ft.Container(
                                    content=ft.Text(
                                        account.issuer[0].upper()
                                        if account.issuer
                                        else "?",
                                        size=18,
                                        weight=ft.FontWeight.BOLD,
                                        color=ft.Colors.WHITE,
                                    ),
                                    width=44,
                                    height=44,
                                    border_radius=14,
                                    gradient=ft.LinearGradient(
                                        begin=ft.Alignment.TOP_LEFT,
                                        end=ft.Alignment.BOTTOM_RIGHT,
                                        colors=[
                                            issuer_color,
                                            ft.Colors.with_opacity(
                                                0.6, issuer_color
                                            ),
                                        ],
                                    ),
                                    alignment=ft.Alignment.CENTER,
                                ),
                                ft.Column(
                                    controls=[
                                        ft.Text(
                                            f"{account.issuer}",
                                            size=16,
                                            weight=ft.FontWeight.W_700,
                                        ),
                                        ft.Text(
                                            account.name,
                                            size=13,
                                            color=ft.Colors.with_opacity(
                                                0.55, ft.Colors.ON_SURFACE
                                            ),
                                        ),
                                    ],
                                    spacing=2,
                                    expand=True,
                                ),
                            ],
                            vertical_alignment=ft.CrossAxisAlignment.CENTER,
                        ),
                        ft.Container(height=8),
                        ft.Container(
                            height=1,
                            bgcolor=ft.Colors.with_opacity(
                                0.08, ft.Colors.ON_SURFACE
                            ),
                        ),
                        ft.Container(height=4),
                        ft.ListTile(
                            leading=ft.Container(
                                content=ft.Icon(ft.Icons.COPY, color="#10B981"),
                                width=36,
                                height=36,
                                border_radius=10,
                                bgcolor=ft.Colors.with_opacity(0.1, "#10B981"),
                                alignment=ft.Alignment.CENTER,
                            ),
                            title=ft.Text(
                                "Copy current code",
                                weight=ft.FontWeight.W_600,
                            ),
                            on_click=_copy,
                        ),
                        ft.ListTile(
                            leading=ft.Container(
                                content=ft.Icon(
                                    ft.Icons.DELETE, color=ft.Colors.RED
                                ),
                                width=36,
                                height=36,
                                border_radius=10,
                                bgcolor=ft.Colors.with_opacity(
                                    0.1, ft.Colors.RED
                                ),
                                alignment=ft.Alignment.CENTER,
                            ),
                            title=ft.Text(
                                "Delete",
                                color=ft.Colors.RED,
                                weight=ft.FontWeight.W_600,
                            ),
                            on_click=_delete,
                        ),
                        ft.Container(height=8),
                    ],
                    tight=True,
                ),
                padding=padding_all(20),
            ),
        )

        self._show_dialog(bottom_sheet)

    def _confirm_delete(self, account: OTPAccount) -> None:
        account_id = account.id

        def _do_delete(e):
            if self._close_dialog(dialog) and account_id in self._cards:
                self.vault.delete_account(account_id)
                self.refresh_accounts()

        dialog = ft.AlertDialog(
            title=ft.Text("Delete Account", weight=ft.FontWeight.W_700),
            content=ft.Text(
                f"Are you sure you want to delete {account.issuer}: {account.name}?\n\n"
                "This action cannot be undone."
            ),
            shape=ft.RoundedRectangleBorder(radius=16),
            actions=[
                ft.TextButton("Cancel", on_click=lambda _: self._close_dialog(dialog)),
                ft.TextButton(
                    "Delete",
                    on_click=_do_delete,
                    style=ft.ButtonStyle(color=ft.Colors.RED),
                ),
            ],
        )
        self._show_dialog(dialog)
