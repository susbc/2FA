"""Backup and restore page.

Design: gradient header, card-based sections with icon badges,
pill-shaped action buttons.
"""

from __future__ import annotations

import asyncio
from collections.abc import Callable

import flet as ft

from src.config import Config
from src.core.otp import OTPAccount
from src.core.vault import Vault, VaultError
from src.ui.files import pick_bytes, save_bytes
from src.ui.flet_compat import (
    border_all,
    button,
    padding_all,
    show_snack_bar,
)
from src.ui.theme import BRAND_GRADIENT
from src.utils.clipboard import copy_to_clipboard
from src.utils.export_import import export_json, export_uri_list, import_json, import_uri_list


def _dismiss(page: ft.Page, dialog: ft.AlertDialog) -> None:
    # Keep the dialog mounted until Flutter has dismissed the native route.
    if dialog.open:
        dialog.open = False
        page.update()


def _notify(page: ft.Page, text: str) -> None:
    show_snack_bar(page, ft.SnackBar(content=ft.Text(text)))


def confirm_plaintext_export(
    page: ft.Page, vault: Vault, format_name: str, *, can_continue: Callable[[], bool] | None = None
) -> None:
    """Only decrypt after explicit confirmation, in the same unlock session."""
    if not vault.is_unlocked:
        return
    session_id = vault.session_id
    delay = min(Config.CLIPBOARD_CLEAR_SECONDS or 30, 30)

    def close(e=None):
        _dismiss(page, dialog)

    async def copy(e):
        if not dialog.open or not vault.is_unlocked or vault.session_id != session_id:
            return
        if can_continue is not None and not can_continue():
            return
        close()
        try:
            accounts = vault.get_all_accounts()
            encode = export_json if format_name == "JSON" else export_uri_list
            if not accounts:
                _notify(page, "No accounts to export")
                return
            await copy_to_clipboard(page, encode(accounts), clear_after=delay)
        except Exception:
            _notify(page, "Could not export all accounts. Check your vault.")

    dialog = ft.AlertDialog(
        title=ft.Text(f"Copy unencrypted {format_name}?"),
        content=ft.Text(
            "This copies all OTP secrets. Other apps may read them. "
            "Use an encrypted backup whenever possible. "
            f"We'll try to clear the clipboard after {delay} seconds."
        ),
        actions=[ft.TextButton("Cancel", on_click=close), ft.TextButton("Copy secrets", on_click=copy)],
    )
    page.show_dialog(dialog)


class BackupPage(ft.Column):
    """Backup and restore page."""

    def __init__(self, vault: Vault, page: ft.Page, can_continue: Callable[[], bool] | None = None):
        super().__init__()
        self.vault = vault
        self.app_page = page
        self._can_continue = can_continue
        self._session_id = vault.session_id
        self._active = True
        self._dialog: ft.AlertDialog | None = None
        self._pending: list[OTPAccount] = []
        self._busy = False

        self.expand = True
        self.controls = [
            ft.Container(
                content=ft.Row(
                    controls=[
                        ft.Column(
                            controls=[
                                ft.Text(
                                    "Backup & Restore",
                                    size=22,
                                    weight=ft.FontWeight.W_800,
                                    color=ft.Colors.WHITE,
                                ),
                                ft.Text(
                                    "Keep your vault safe",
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
                                ft.Icons.CLOUD_DONE,
                                size=22,
                                color=ft.Colors.WHITE,
                            ),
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
            ft.Container(height=8),
            ft.ListView(
                controls=[
                    self._card_section(
                        icon=ft.Icons.BACKUP,
                        icon_color="#10B981",
                        title="Export",
                        controls=[
                            button(
                                "Export Encrypted Backup",
                                icon=ft.Icons.ENHANCED_ENCRYPTION,
                                on_click=self._export_encrypted,
                                style=ft.ButtonStyle(
                                    shape=ft.RoundedRectangleBorder(radius=12),
                                ),
                            ),
                            button(
                                "Copy unencrypted JSON",
                                icon=ft.Icons.CODE,
                                on_click=self._export_json,
                                style=ft.ButtonStyle(
                                    shape=ft.RoundedRectangleBorder(radius=12),
                                ),
                            ),
                            button(
                                "Copy unencrypted URI list",
                                icon=ft.Icons.LINK,
                                on_click=self._export_uris,
                                style=ft.ButtonStyle(
                                    shape=ft.RoundedRectangleBorder(radius=12),
                                ),
                            ),
                        ],
                    ),
                    self._card_section(
                        icon=ft.Icons.RESTORE,
                        icon_color="#06B6D4",
                        title="Import",
                        controls=[
                            button(
                                "Import Encrypted Backup",
                                icon=ft.Icons.LOCK_OPEN,
                                on_click=self._import_encrypted,
                                style=ft.ButtonStyle(
                                    shape=ft.RoundedRectangleBorder(radius=12),
                                ),
                            ),
                            button(
                                "Import from JSON File",
                                icon=ft.Icons.UPLOAD_FILE,
                                on_click=self._import_json_file,
                                style=ft.ButtonStyle(
                                    shape=ft.RoundedRectangleBorder(radius=12),
                                ),
                            ),
                            button(
                                "Import from URI List",
                                icon=ft.Icons.CONTENT_PASTE_GO,
                                on_click=self._import_uris,
                                style=ft.ButtonStyle(
                                    shape=ft.RoundedRectangleBorder(radius=12),
                                ),
                            ),
                        ],
                    ),
                ],
                spacing=10,
                expand=True,
            ),
        ]

    def _card_section(
        self,
        *,
        icon: str,
        icon_color: str,
        title: str,
        controls: list,
    ) -> ft.Container:
        return ft.Container(
            content=ft.Column(
                controls=[
                    ft.Row(
                        controls=[
                            ft.Container(
                                content=ft.Icon(icon, size=18, color=icon_color),
                                width=36,
                                height=36,
                                border_radius=10,
                                bgcolor=ft.Colors.with_opacity(0.1, icon_color),
                                alignment=ft.Alignment.CENTER,
                            ),
                            ft.Text(title, size=15, weight=ft.FontWeight.W_700),
                        ],
                        spacing=10,
                        vertical_alignment=ft.CrossAxisAlignment.CENTER,
                    ),
                    ft.Container(height=8),
                    ft.Column(controls=controls, spacing=12, horizontal_alignment=ft.CrossAxisAlignment.STRETCH),
                ],
                spacing=0,
            ),
            padding=padding_all(16),
            border_radius=16,
            bgcolor=ft.Colors.with_opacity(0.03, ft.Colors.ON_SURFACE),
            border=border_all(1, ft.Colors.with_opacity(0.06, ft.Colors.ON_SURFACE)),
            shadow=[
                ft.BoxShadow(
                    spread_radius=0,
                    blur_radius=10,
                    color=ft.Colors.with_opacity(0.05, ft.Colors.ON_SURFACE),
                    offset=ft.Offset(0, 3),
                ),
            ],
            margin=ft.Margin(12, 0, 12, 0),
        )

    def _current(self) -> bool:
        return (
            self._active and self.vault.is_unlocked and self._session_id == self.vault.session_id
            and (self._can_continue is None or self._can_continue())
        )

    def will_unmount(self):
        self._active = False
        self._close()

    def _close(self, e=None):
        self._pending.clear()
        dialog, self._dialog = self._dialog, None
        if dialog:
            if isinstance(dialog.content, ft.TextField):
                dialog.content.value = ""
            _dismiss(self.app_page, dialog)

    def _prompt(self, title: str, content: ft.Control, action: str, callback) -> None:
        def dismiss(e):
            if self._dialog is dialog:
                self._close()

        dialog = ft.AlertDialog(
            title=ft.Text(title),
            content=content,
            actions=[
                ft.TextButton("Cancel", on_click=dismiss),
                ft.TextButton(action, on_click=callback),
            ],
            on_dismiss=dismiss,
        )
        self._dialog = dialog
        self.app_page.show_dialog(dialog)

    def _export_json(self, e):
        if self._current():
            confirm_plaintext_export(self.app_page, self.vault, "JSON", can_continue=self._current)

    def _export_uris(self, e):
        if self._current():
            confirm_plaintext_export(self.app_page, self.vault, "URI", can_continue=self._current)

    def _export_encrypted(self, e):
        self._password_prompt(export=True)

    def _import_encrypted(self, e):
        self._password_prompt(export=False)

    def _password_prompt(self, *, export: bool):
        if not self._current() or self._busy:
            return
        field = ft.TextField(label="Backup Password", password=True, can_reveal_password=True)

        async def submit(e):
            if not self._current() or self._busy or not self._dialog or self._dialog.content is not field:
                return
            if not field.value:
                field.error = "Enter the backup password"
                self.app_page.update()
                return
            password = field.value
            self._close()
            self._busy = True
            try:
                if export:
                    await self._save_backup(password)
                else:
                    data = await pick_bytes("Select Backup File", "bin")
                    if data is not None and self._current():
                        accounts = await asyncio.to_thread(self.vault.decode_backup, data, password)
                        self._preview(accounts)
            except VaultError as exc:
                if self._current():
                    _notify(self.app_page, str(exc))
            except Exception:
                if self._current():
                    _notify(self.app_page, "Could not save backup" if export else "Could not read backup")
            finally:
                self._busy = False

        action = "Export" if export else "Import"
        self._prompt(f"{action} Encrypted Backup", field, action, submit)

    async def _save_backup(self, password: str):
        data = await asyncio.to_thread(self.vault.export_encrypted_backup, password)
        if not self._current():
            return
        page = self.app_page
        if await save_bytes(page, "Save Backup", "two_fa_backup.bin", data, self._current):
            _notify(page, "Backup download requested" if page.web else "Backup exported successfully")

    async def _import_json_file(self, e):
        if not self._current() or self._busy:
            return
        self._busy = True
        try:
            data = await pick_bytes("Select JSON File", "json")
            if data is not None and self._current():
                self._preview(import_json(data.decode("utf-8-sig")))
        except Exception:
            if self._current():
                _notify(self.app_page, "Could not read JSON. Check the file and account details.")
        finally:
            self._busy = False

    def _import_uris(self, e):
        if not self._current() or self._busy:
            return
        field = ft.TextField(
            label="Paste one otpauth:// URI per line", multiline=True, min_lines=4, max_lines=8,
        )

        def submit(e):
            if not self._current() or not self._dialog or self._dialog.content is not field:
                return
            if not field.value.strip():
                field.error = "Enter at least one URI"
                self.app_page.update()
                return
            try:
                accounts = import_uri_list(field.value, strict=True)
            except ValueError as exc:
                field.error = str(exc)
                self.app_page.update()
                return
            self._close()
            self._preview(accounts)

        self._prompt("Import from URI List", field, "Preview", submit)

    def _preview(self, accounts: list[OTPAccount]):
        if not self._current():
            return
        try:
            new, duplicates = self.vault.preview_import(accounts)
        except Exception:
            _notify(self.app_page, "Could not check the accounts for duplicates")
            return
        message = f"{new} new accounts. {duplicates} duplicates will be skipped."
        if not new:
            _notify(self.app_page, message)
            return
        self._pending = accounts

        def confirm(e):
            if not self._current() or self._pending is not accounts or not self._pending:
                return
            try:
                count = self.vault.import_accounts(self._pending)
            except Exception:
                message = "Import failed. No accounts were added."
            else:
                message = f"Imported {count} accounts"
            self._close()
            _notify(self.app_page, message)

        self._prompt("Confirm import", ft.Text(message), "Import", confirm)
