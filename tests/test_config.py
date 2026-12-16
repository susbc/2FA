"""Tests for persisted application settings."""

import json
from pathlib import Path

import pytest

from src.config import Config


@pytest.fixture(autouse=True)
def settings(tmp_path, monkeypatch):
    monkeypatch.setattr(Config, "get_data_dir", staticmethod(lambda: tmp_path))
    monkeypatch.setattr(Config, "GITHUB_CLIENT_ID", "")
    monkeypatch.setattr(Config, "AUTO_LOCK_SECONDS", 300)
    monkeypatch.setattr(Config, "CLIPBOARD_CLEAR_SECONDS", 30)
    return Config.get_settings_path()


def test_settings_roundtrip_persists_values(settings):
    Config.save_settings(github_client_id="client-123", auto_lock_seconds=60)
    Config.save_settings(clipboard_clear_seconds=0)
    Config.GITHUB_CLIENT_ID = ""
    Config.AUTO_LOCK_SECONDS = 300
    Config.CLIPBOARD_CLEAR_SECONDS = 30

    Config.load_settings()

    assert Config.GITHUB_CLIENT_ID == "client-123"
    assert Config.AUTO_LOCK_SECONDS == 60
    assert Config.CLIPBOARD_CLEAR_SECONDS == 0
    assert "github_client_secret" not in json.loads(settings.read_text())


def test_load_migrates_secret_and_keeps_other_settings(settings):
    data = {"github_client_id": "test", "auto_lock_seconds": 60, "future_option": True}
    settings.write_text(json.dumps(dict(data, github_client_secret="legacy")))
    Config.load_settings()
    assert Config.GITHUB_CLIENT_ID == "test"
    assert Config.AUTO_LOCK_SECONDS == 60
    assert json.loads(settings.read_text()) == data
    Config.save_settings(clipboard_clear_seconds=10)
    assert json.loads(settings.read_text()) == dict(data, clipboard_clear_seconds=10)


@pytest.mark.parametrize(
    "content", [b"[]", b"{", b"\xff", b'{"auto_lock_seconds": -1}', b'{"auto_lock_seconds": false}']
)
def test_corrupt_settings_fall_back_to_defaults(settings, content):
    settings.write_bytes(content)
    Config.AUTO_LOCK_SECONDS = 0
    Config.load_settings()
    assert Config.AUTO_LOCK_SECONDS == 300
    assert settings.read_bytes() == content


def test_failed_write_preserves_file_and_runtime_values(settings, monkeypatch):
    Config.save_settings(auto_lock_seconds=60)
    original = settings.read_bytes()

    def fail(*args):
        raise OSError("disk full")

    monkeypatch.setattr(Path, "replace", fail)
    with pytest.raises(OSError):
        Config.save_settings(auto_lock_seconds=0)
    assert Config.AUTO_LOCK_SECONDS == 60
    assert settings.read_bytes() == original
    assert list(settings.parent.iterdir()) == [settings]


def test_partial_save_preserves_existing_settings_without_prior_load(settings):
    settings.write_text(
        json.dumps(
            {
                "github_client_secret": "deprecated",
                "github_client_id": "saved-id",
                "auto_lock_seconds": 60,
            }
        )
    )
    Config.save_settings(clipboard_clear_seconds=10)
    assert json.loads(settings.read_text()) == {
        "auto_lock_seconds": 60,
        "clipboard_clear_seconds": 10,
        "github_client_id": "saved-id",
    }
