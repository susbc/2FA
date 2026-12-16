"""Clipboard operations run on the page's event loop."""

from __future__ import annotations

import asyncio
import hashlib
import logging

import flet as ft

from src.config import Config
from src.ui.flet_compat import get_clipboard, set_clipboard, show_snack_bar


async def _clear_later(page: ft.Page, digest: bytes, delay: int) -> None:
    # Keep only a fingerprint during the delay, especially for plaintext exports.
    await asyncio.sleep(delay)
    try:
        current = await get_clipboard(page)
        if current is not None and hashlib.sha256(current.encode()).digest() == digest:
            await set_clipboard(page, "")
    except Exception:
        # The OS may restrict clipboard access after the app loses focus.
        logging.getLogger(__name__).warning("Could not clear the clipboard")


async def copy_to_clipboard(page: ft.Page, text: str, clear_after: int | None = None) -> bool:
    """Copy and schedule at most one clear per page, preserving newer clipboard data."""
    if clear_after is None:
        clear_after = Config.CLIPBOARD_CLEAR_SECONDS
    try:
        await set_clipboard(page, text)
    except Exception:
        show_snack_bar(page, ft.SnackBar(content=ft.Text("Could not copy to clipboard")))
        return False

    previous = getattr(page, "_clipboard_clear_task", None)
    if previous:
        previous.cancel()
    page._clipboard_clear_task = None
    if clear_after > 0:
        digest = hashlib.sha256(text.encode()).digest()
        page._clipboard_clear_task = asyncio.create_task(_clear_later(page, digest, clear_after))
    show_snack_bar(page, ft.SnackBar(content=ft.Text("Copied to clipboard"), duration=2000))
    return True
