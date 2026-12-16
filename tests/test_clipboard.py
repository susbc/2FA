"""No tests access the system clipboard."""

import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

import flet as ft
import pytest

from src.utils.clipboard import copy_to_clipboard


@pytest.fixture
def clipboard(monkeypatch):
    service = AsyncMock()
    monkeypatch.setattr(ft, "Clipboard", lambda: service)
    page = SimpleNamespace(show_snack_bar=Mock())
    return page, service


async def test_failed_write_does_not_report_success(clipboard):
    page, service = clipboard
    service.set.side_effect = OSError("rejected")
    assert not await copy_to_clipboard(page, "example")
    service.set.assert_awaited_once_with("example")
    assert "Could not copy" in page.show_snack_bar.call_args.args[0].content.value
    assert not hasattr(page, "_clipboard_clear_task")


@pytest.mark.parametrize("later,cleared", [("first", True), ("other", False), (None, False)])
async def test_clear_only_own_data(clipboard, later, cleared):
    page, service = clipboard
    service.get.return_value = later
    assert await copy_to_clipboard(page, "first", clear_after=0.001)
    await page._clipboard_clear_task
    service.get.assert_awaited_once()
    assert service.set.await_count == 1 + cleared
    if cleared:
        service.set.assert_awaited_with("")


async def test_second_copy_resets_delay_even_for_same_code(clipboard):
    page, service = clipboard
    await copy_to_clipboard(page, "first")
    earlier = page._clipboard_clear_task
    await copy_to_clipboard(page, "first", clear_after=0)
    await asyncio.sleep(0)
    assert earlier.cancelled() and page._clipboard_clear_task is None
    service.get.assert_not_awaited()
