"""File picker operations on desktop, mobile (including content URIs) and web."""

from __future__ import annotations

import asyncio
import os
from collections.abc import Callable
from pathlib import Path
from tempfile import NamedTemporaryFile

import flet as ft


async def pick_bytes(title: str, extension: str | None = None) -> bytes | None:
    files = await ft.FilePicker().pick_files(
        dialog_title=title,
        file_type=ft.FilePickerFileType.CUSTOM if extension else ft.FilePickerFileType.IMAGE,
        allowed_extensions=[extension] if extension else None,
        with_data=True,
    )
    if not files:
        return None
    selected = files[0]
    if selected.bytes is not None:
        return selected.bytes
    if selected.path and "://" not in selected.path:
        return await asyncio.to_thread(Path(selected.path).read_bytes)
    raise OSError("The selected file is unavailable")


def _save_desktop(path: Path, data: bytes) -> None:
    # A failed write must not truncate a previous backup.
    tmp = NamedTemporaryFile(dir=path.parent, delete=False)
    scratch = Path(tmp.name)
    try:
        with tmp:
            tmp.write(data)
            tmp.flush()
            os.fsync(tmp.fileno())
        scratch.replace(path)
    finally:
        scratch.unlink(missing_ok=True)


async def save_bytes(
    page: ft.Page,
    title: str,
    filename: str,
    data: bytes,
    can_continue: Callable[[], bool],
) -> bool:
    """Save only the requested bytes. Mobile returns a URI, desktop returns a path."""
    native_save = page.web or page.platform.is_mobile()
    path = await ft.FilePicker().save_file(
        dialog_title=title,
        file_name=filename,
        file_type=ft.FilePickerFileType.CUSTOM,
        allowed_extensions=[Path(filename).suffix.lstrip(".")],
        src_bytes=data if native_save else None,
    )
    if not can_continue():
        return False
    if page.web:
        return True  # A browser download has no local return path.
    if not path:
        return False
    if not native_save:
        await asyncio.to_thread(_save_desktop, Path(path), data)
    return can_continue()
