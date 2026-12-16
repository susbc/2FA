"""GitHub-specific card component for the GitHub integration page.

Design: elevated card with gradient left accent,
and modern layout consistent with OTP cards.
"""

from __future__ import annotations

import time
from collections.abc import Awaitable, Callable

import flet as ft

from src.core.otp import OTPAccount, OTPService
from src.ui.flet_compat import border_all, padding_all


class GitHubCard(ft.GestureDetector):
    """A local GitHub TOTP account, independent of the linked OAuth identity."""

    def __init__(
        self,
        account: OTPAccount,
        on_copy: Callable[[str], Awaitable[None]],
        on_login: Callable[[], Awaitable[None]],
    ):
        self.account = account
        self._on_copy = on_copy
        self._on_login = on_login

        github_color = ft.Colors.ON_SURFACE
        self._code_text = ft.Text(
            "",
            size=26,
            weight=ft.FontWeight.BOLD,
            font_family="monospace",
            color=github_color,
        )

        # Action buttons
        copy_btn = ft.Container(
            content=ft.Icon(ft.Icons.COPY, size=18, color=github_color),
            width=36,
            height=36,
            border_radius=10,
            bgcolor=ft.Colors.with_opacity(0.08, github_color),
            alignment=ft.Alignment.CENTER,
            on_click=self._handle_copy,
            ink=True,
        )
        open_btn = ft.Container(
            content=ft.Icon(ft.Icons.OPEN_IN_BROWSER, size=18, color=github_color),
            width=36,
            height=36,
            border_radius=10,
            bgcolor=ft.Colors.with_opacity(0.08, github_color),
            alignment=ft.Alignment.CENTER,
            on_click=self._handle_login,
            ink=True,
        )

        # Left accent stripe
        accent_stripe = ft.Container(
            width=4,
            border_radius=ft.BorderRadius.only(top_left=14, bottom_left=14),
            gradient=ft.LinearGradient(
                begin=ft.Alignment.TOP_CENTER,
                end=ft.Alignment.BOTTOM_CENTER,
                colors=[
                    github_color,
                    ft.Colors.with_opacity(0.3, github_color),
                ],
                tile_mode=ft.GradientTileMode.CLAMP,
            ),
        )

        card_body = ft.Container(
            content=ft.Row(
                controls=[
                    accent_stripe,
                    ft.Container(
                        content=ft.Column(
                            controls=[
                                ft.Row(
                                    controls=[
                                        ft.CircleAvatar(
                                            content=ft.Text(
                                                account.name[0].upper() if account.name else "G"
                                            ),
                                            radius=20,
                                        ),
                                        ft.Column(
                                            controls=[
                                                ft.Text(
                                                    account.name,
                                                    size=15,
                                                    weight=ft.FontWeight.W_700,
                                                ),
                                                ft.Text(
                                                    account.issuer,
                                                    size=12,
                                                    color=ft.Colors.with_opacity(
                                                        0.55,
                                                        ft.Colors.ON_SURFACE,
                                                    ),
                                                ),
                                            ],
                                            spacing=2,
                                            expand=True,
                                        ),
                                    ],
                                    alignment=ft.MainAxisAlignment.START,
                                    vertical_alignment=ft.CrossAxisAlignment.CENTER,
                                ),
                                ft.Container(height=8),
                                ft.Row(
                                    controls=[
                                        self._code_text,
                                        ft.Container(expand=True),
                                        copy_btn,
                                        ft.Container(width=6),
                                        open_btn,
                                    ],
                                    alignment=ft.MainAxisAlignment.SPACE_BETWEEN,
                                    vertical_alignment=ft.CrossAxisAlignment.CENTER,
                                ),
                            ],
                            spacing=0,
                            tight=True,
                        ),
                        expand=True,
                        padding=padding_all(14),
                    ),
                ],
                spacing=0,
            ),
            border_radius=14,
            bgcolor=ft.Colors.with_opacity(0.03, ft.Colors.ON_SURFACE),
            border=border_all(1, ft.Colors.with_opacity(0.06, ft.Colors.ON_SURFACE)),
            shadow=[
                ft.BoxShadow(
                    spread_radius=0,
                    blur_radius=12,
                    color=ft.Colors.with_opacity(0.08, ft.Colors.ON_SURFACE),
                    offset=ft.Offset(0, 4),
                ),
            ],
            ink=True,
        )

        super().__init__(content=card_body)

        self._step: int | None = None
        self.refresh()

    def refresh(self) -> bool:
        """Recompute only when entering a new time step."""
        now = int(time.time())
        step = now // self.account.period
        if self._step == step:
            return False
        self._set_code(OTPService.generate_for_account(self.account, timestamp=now), step)
        return True

    def _set_code(self, code: str, step: int) -> None:
        mid = len(code) // 2
        self._code_text.value = f"{code[:mid]} {code[mid:]}"
        self._step = step

    async def _handle_copy(self, e) -> None:
        now = int(time.time())
        step = now // self.account.period
        code = OTPService.generate_for_account(self.account, timestamp=now)
        self._set_code(code, step)
        await self._on_copy(code)

    async def _handle_login(self, e) -> None:
        await self._on_login()
