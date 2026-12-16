"""Application configuration management."""

from __future__ import annotations

import json
import logging
import os
import tempfile
from pathlib import Path
from typing import Any


class Config:
    """Central configuration for the 2FA Authenticator app."""

    # App info
    APP_NAME = "2FA Authenticator"
    APP_VERSION = "1.1.1"

    @staticmethod
    def get_assets_dir() -> Path:
        """Resolve resources for both the installed wheel and the Flet app bundle."""
        package = Path(__file__).resolve().parent
        bundled = package / "assets"
        return bundled if bundled.is_dir() else package.parent / "assets"

    # Database
    DB_NAME = "two_fa.db"

    # Encryption (Argon2id parameters)
    ARGON2_TIME_COST = 3  # iterations
    ARGON2_MEMORY_COST = 65536  # 64 MB in KB
    ARGON2_PARALLELISM = 4
    ARGON2_SALT_LENGTH = 16  # bytes

    # TOTP defaults (GitHub compatible)
    TOTP_ALGORITHM = "SHA1"
    TOTP_DIGITS = 6
    TOTP_PERIOD = 30  # seconds

    # Security
    DEFAULT_AUTO_LOCK_SECONDS = 300
    DEFAULT_CLIPBOARD_CLEAR_SECONDS = 30
    AUTO_LOCK_SECONDS = DEFAULT_AUTO_LOCK_SECONDS
    CLIPBOARD_CLEAR_SECONDS = DEFAULT_CLIPBOARD_CLEAR_SECONDS
    MAX_UNLOCK_ATTEMPTS = 5
    UNLOCK_DELAY_SECONDS = 30  # delay after max attempts

    # GitHub OAuth
    GITHUB_CLIENT_ID = ""
    GITHUB_DEVICE_CODE_URL = "https://github.com/login/device/code"
    GITHUB_TOKEN_URL = "https://github.com/login/oauth/access_token"
    GITHUB_API_BASE = "https://api.github.com"

    @staticmethod
    def get_data_dir() -> Path:
        """Get the application data directory.

        When packaged by Flet (mobile or desktop), Flet exposes a writable,
        persistent, app-specific storage directory via the ``FLET_APP_STORAGE_DATA``
        environment variable. On Android/iOS this is the *only* writable location,
        so it must take precedence over any platform-specific home-dir guess. The
        platform branches below are fallbacks for running un-packaged in dev.
        """
        storage = os.getenv("FLET_APP_STORAGE_DATA")
        if storage:
            return Path(storage)

        import platform

        system = platform.system()
        if system == "Darwin":
            return Path.home() / "Library" / "Application Support" / "TwoFA"
        elif system == "Windows":
            return Path.home() / "AppData" / "Local" / "TwoFA"
        else:
            return Path.home() / ".two-fa"

    @classmethod
    def get_db_path(cls) -> Path:
        """Get the full database file path."""
        data_dir = cls.get_data_dir()
        data_dir.mkdir(parents=True, exist_ok=True)
        return data_dir / cls.DB_NAME

    @classmethod
    def get_settings_path(cls) -> Path:
        """Get the full settings file path."""
        data_dir = cls.get_data_dir()
        data_dir.mkdir(parents=True, exist_ok=True)
        return data_dir / "settings.json"

    @classmethod
    def load_settings(cls) -> None:
        """Load settings, removing the obsolete plaintext OAuth secret on upgrade."""
        cls.GITHUB_CLIENT_ID = ""
        cls.AUTO_LOCK_SECONDS = cls.DEFAULT_AUTO_LOCK_SECONDS
        cls.CLIPBOARD_CLEAR_SECONDS = cls.DEFAULT_CLIPBOARD_CLEAR_SECONDS
        try:
            path = cls.get_settings_path()
            data = _read_settings(path)
        except OSError:
            logging.warning("Could not read settings. Using default values.")
            return

        client_id = data.get("github_client_id")
        if isinstance(client_id, str):
            cls.GITHUB_CLIENT_ID = client_id.strip()
        cls.AUTO_LOCK_SECONDS = _seconds(data.get("auto_lock_seconds"), cls.AUTO_LOCK_SECONDS)
        cls.CLIPBOARD_CLEAR_SECONDS = _seconds(
            data.get("clipboard_clear_seconds"), cls.CLIPBOARD_CLEAR_SECONDS
        )
        if "github_client_secret" in data:
            del data["github_client_secret"]
            try:
                _write_settings(path, data)
            except OSError:
                logging.warning("Could not remove legacy GitHub secret from settings.")

    @classmethod
    def save_settings(
        cls,
        *,
        github_client_id: str | None = None,
        auto_lock_seconds: int | None = None,
        clipboard_clear_seconds: int | None = None,
    ) -> None:
        """Apply in-memory changes only once the settings file is replaced."""
        path = cls.get_settings_path()
        data = _read_settings(path)
        data.pop("github_client_secret", None)
        if github_client_id is None:
            github_client_id = data.get("github_client_id")
        if auto_lock_seconds is None:
            auto_lock_seconds = data.get("auto_lock_seconds")
        if clipboard_clear_seconds is None:
            clipboard_clear_seconds = data.get("clipboard_clear_seconds")
        data.update(
            github_client_id=(
                github_client_id.strip()
                if isinstance(github_client_id, str)
                else cls.GITHUB_CLIENT_ID
            ),
            auto_lock_seconds=_seconds(auto_lock_seconds, cls.AUTO_LOCK_SECONDS),
            clipboard_clear_seconds=_seconds(clipboard_clear_seconds, cls.CLIPBOARD_CLEAR_SECONDS),
        )
        _write_settings(path, data)
        cls.GITHUB_CLIENT_ID = data["github_client_id"]
        cls.AUTO_LOCK_SECONDS = data["auto_lock_seconds"]
        cls.CLIPBOARD_CLEAR_SECONDS = data["clipboard_clear_seconds"]


def _read_settings(path: Path) -> dict[str, Any]:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return {}
    except (ValueError, RecursionError):
        logging.warning("Invalid settings file. Using default values.")
        return {}
    return data if isinstance(data, dict) else {}


def _write_settings(path: Path, data: dict[str, Any]) -> None:
    temp = tempfile.NamedTemporaryFile(mode="w", dir=path.parent, encoding="utf-8", delete=False)
    temp_path = Path(temp.name)
    try:
        with temp:
            json.dump(data, temp, indent=2)
            temp.flush()
            os.fsync(temp.fileno())
        temp_path.replace(path)
    finally:
        temp_path.unlink(missing_ok=True)


def _seconds(value: Any, default: int) -> int:
    if isinstance(value, str) and value.isdecimal():
        try:
            value = int(value)
        except ValueError:
            return default
    return value if type(value) is int and value >= 0 else default
