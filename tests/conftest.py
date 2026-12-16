"""Keep settings and databases isolated even when a real vault exists locally."""

import pytest

from src.config import Config


@pytest.fixture(autouse=True)
def isolated_config(tmp_path, monkeypatch):
    monkeypatch.setenv("FLET_APP_STORAGE_DATA", str(tmp_path / "app-data"))
    for key in ("GITHUB_CLIENT_ID", "AUTO_LOCK_SECONDS", "CLIPBOARD_CLEAR_SECONDS"):
        monkeypatch.setattr(Config, key, getattr(Config, key))
