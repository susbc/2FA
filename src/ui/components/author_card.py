"""Local author and sponsorship information. No payment or account APIs."""

from __future__ import annotations

import asyncio
from collections.abc import Callable

import flet as ft

from src.config import Config
from src.ui.files import save_bytes
from src.ui.flet_compat import border_all, show_snack_bar
from src.ui.theme import brand_logo

WECHAT_CONTACT = "support/wechat-contact.jpg"
PAYMENT_CODES = {
    "wechat": ("support/wechat-pay.jpg", "微信支付", "WeChat Pay"),
    "alipay": ("support/alipay.jpg", "支付宝", "Alipay"),
}


class AuthorCard(ft.Container):
    """Keep payment codes and the author's personal WeChat code in separate dialogs."""

    def __init__(self, page: ft.Page, can_interact: Callable[[], bool]):
        self._app_page = page
        self._can_interact = can_interact
        self._dialog: ft.AlertDialog | None = None
        self._sponsor_tile = self._tile(
            ft.Icons.FAVORITE_ROUNDED,
            "#E14B77",
            "赞助支持",
            "Sponsor via WeChat Pay or Alipay",
            lambda _: self._open(sponsor=True),
        )
        self._contact_tile = self._tile(
            ft.Icons.CHAT_BUBBLE_OUTLINE_ROUNDED,
            "#0BA879",
            "联系作者",
            "Contact the author on WeChat",
            lambda _: self._open(sponsor=False),
        )
        header = ft.Row(
            controls=[
                ft.Container(
                    content=brand_logo(64),
                    padding=5,
                    bgcolor=ft.Colors.WHITE,
                    border_radius=16,
                ),
                ft.Column(
                    controls=[
                        ft.Text("溯算编程", size=19, weight=ft.FontWeight.W_700),
                        ft.Text(
                            "SUSUAN PROGRAMMING",
                            size=11,
                            weight=ft.FontWeight.W_500,
                            color=ft.Colors.ON_SURFACE_VARIANT,
                        ),
                    ],
                    spacing=3,
                    expand=True,
                ),
            ],
            spacing=14,
        )
        super().__init__(
            content=ft.Column(
                controls=[
                    ft.Container(header, padding=ft.Padding(8, 6, 8, 12)),
                    ft.Divider(height=1, color=ft.Colors.with_opacity(0.10, ft.Colors.ON_SURFACE)),
                    self._sponsor_tile,
                    self._contact_tile,
                ],
                spacing=4,
            ),
            padding=10,
            margin=ft.Margin(12, 0, 12, 0),
            border_radius=16,
            border=border_all(1, ft.Colors.with_opacity(0.13, "#528AF0")),
            gradient=ft.LinearGradient(
                begin=ft.Alignment.TOP_LEFT,
                end=ft.Alignment.BOTTOM_RIGHT,
                colors=[
                    ft.Colors.with_opacity(0.10, "#408BFF"),
                    ft.Colors.with_opacity(0.03, "#08BBD1"),
                ],
            ),
        )

    @staticmethod
    def _tile(icon, color: str, title: str, subtitle: str, on_click: Callable) -> ft.ListTile:
        return ft.ListTile(
            leading=ft.Container(
                content=ft.Icon(icon, color=color, size=20),
                bgcolor=ft.Colors.with_opacity(0.12, color),
                width=36,
                height=36,
                border_radius=11,
                alignment=ft.Alignment.CENTER,
            ),
            title=ft.Text(title, size=15, weight=ft.FontWeight.W_600),
            subtitle=ft.Text(subtitle, size=12, color=ft.Colors.ON_SURFACE_VARIANT),
            trailing=ft.Icon(ft.Icons.CHEVRON_RIGHT_ROUNDED, size=20),
            content_padding=ft.Padding(8, 0, 8, 0),
            horizontal_spacing=12,
            shape=ft.RoundedRectangleBorder(radius=12),
            on_click=on_click,
        )

    def will_unmount(self):
        self._close()

    def _close(self):
        dialog, self._dialog = self._dialog, None
        if dialog is not None and dialog.open:
            dialog.open = False
            dialog.update()

    def _open(self, *, sponsor: bool):
        if self._dialog is not None or not self._can_interact():
            return

        def current() -> bool:
            return self._dialog is dialog and dialog.open and self._can_interact()

        def close(_):
            if self._dialog is dialog:
                self._close()

        def select(e):
            nonlocal source
            if not current() or save_button.disabled:
                return
            selected = e.control.selected
            if len(selected) != 1 or selected[0] not in PAYMENT_CODES:
                return
            source, image.semantics_label, hint.value = self._payment_details(selected[0])
            image.src = source
            dialog.update()

        async def save(_):
            if not current() or save_button.disabled:
                return
            save_button.disabled = True
            if sponsor:
                picker.disabled = True
            dialog.update()
            try:
                path = Config.get_assets_dir() / source
                data = await asyncio.to_thread(path.read_bytes)
                if not current():
                    return
                saved = await save_bytes(
                    self._app_page,
                    "保存二维码",
                    path.name,
                    data,
                    current,
                )
                if not saved:
                    return
                message = "已请求下载二维码" if self._app_page.web else "二维码已保存"
            except OSError:
                message = "无法保存二维码。请检查文件权限或使用截图。"
            except Exception:
                message = "保存失败。请重试或使用截图。"
            finally:
                if current():
                    save_button.disabled = False
                    if sponsor:
                        picker.disabled = False
                    dialog.update()
            if current():
                show_snack_bar(self._app_page, ft.SnackBar(content=ft.Text(message)))

        content = []
        if sponsor:
            title = "赞助支持 · Sponsor"
            source, description, instructions = self._payment_details("wechat")
            picker = ft.SegmentedButton(
                segments=[
                    ft.Segment(value=k, label=label) for k, (_, label, _) in PAYMENT_CODES.items()
                ],
                selected=["wechat"],
                show_selected_icon=False,
                padding=ft.Padding.all(0),
                on_change=select,
            )
            content.append(picker)
        else:
            title = "联系作者 · Contact"
            source = WECHAT_CONTACT
            description = "作者微信二维码 · WeChat contact"
            instructions = (
                "用微信扫码添加作者。也可保存后从相册识别。\n请勿发送主密码、密钥或验证码。"
            )

        image = ft.Image(
            src=source,
            semantics_label=description,
            width=276,
            height=300 if sponsor else 270,
            fit=ft.BoxFit.CONTAIN,
            gapless_playback=False,
            error_content=ft.Text("二维码加载失败。请重新打开。"),
        )
        hint = ft.Text(
            instructions,
            color=ft.Colors.ON_SURFACE_VARIANT,
            size=13,
            text_align=ft.TextAlign.CENTER,
        )
        content.extend([image, hint])
        save_button = ft.FilledTonalButton(
            "保存二维码", icon=ft.Icons.DOWNLOAD_ROUNDED, on_click=save
        )
        dialog = ft.AlertDialog(
            title=ft.Text(title, size=19, weight=ft.FontWeight.W_700),
            content=ft.Column(
                controls=content,
                width=276,
                tight=True,
                spacing=12,
                horizontal_alignment=ft.CrossAxisAlignment.CENTER,
            ),
            scrollable=True,
            inset_padding=ft.Padding.all(16),
            content_padding=ft.Padding(20, 14, 20, 8),
            actions=[ft.TextButton("关闭", on_click=close), save_button],
            on_dismiss=close,
        )
        self._dialog = dialog
        self._app_page.show_dialog(dialog)

    @staticmethod
    def _payment_details(method: str) -> tuple[str, str, str]:
        source, label, name = PAYMENT_CODES[method]
        app = "微信" if method == "wechat" else "支付宝"
        return (
            source,
            f"{label}赞助码 · {name}",
            f"用{app}扫码或保存后从相册识别。\n赞助完全自愿。感谢你的支持。",
        )
