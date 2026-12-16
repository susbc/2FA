"""A dismissible release notice that leaves the vault usable."""

from collections.abc import Callable

import flet as ft

from src.config import Config
from src.github.releases import RELEASES_URL
from src.ui.flet_compat import show_snack_bar


class UpdateNotice(ft.Container):
    def __init__(self, page: ft.Page, on_activity: Callable[[], bool]):
        self._app_page = page
        self._on_activity = on_activity
        self._versions = ft.Text(size=12, color=ft.Colors.ON_SURFACE_VARIANT)
        self._view = ft.TextButton("查看更新", on_click=self._open_release)
        self._close = ft.IconButton(
            icon=ft.Icons.CLOSE_ROUNDED,
            icon_size=18,
            tooltip="下次解锁时再提醒",
            on_click=self._dismiss,
        )
        super().__init__(
            visible=False,
            padding=ft.Padding(14, 8, 6, 8),
            bgcolor=ft.Colors.with_opacity(0.09, "#6366F1"),
            content=ft.Row(
                [
                    ft.Icon(ft.Icons.SYSTEM_UPDATE_ALT, size=21, color=ft.Colors.PRIMARY),
                    ft.Column(
                        [
                            ft.Text("发现新版本", size=14, weight=ft.FontWeight.W_600),
                            self._versions,
                        ],
                        spacing=2,
                        expand=True,
                    ),
                    self._view,
                    self._close,
                ],
                spacing=6,
            ),
        )

    def show_version(self, version: str) -> None:
        self._versions.value = f"v{Config.APP_VERSION} → v{version}"
        self.visible = True
        self.update()

    def _dismiss(self, e) -> None:
        if self.visible and self._on_activity():
            self.visible = False
            self.update()

    async def _open_release(self, e) -> None:
        if not self.visible or not self._on_activity():
            return
        try:
            await ft.UrlLauncher().launch_url(RELEASES_URL)
        except Exception:
            if self.visible and self._on_activity():
                show_snack_bar(
                    self._app_page, ft.SnackBar(content=ft.Text(f"请手动打开 {RELEASES_URL}"))
                )
