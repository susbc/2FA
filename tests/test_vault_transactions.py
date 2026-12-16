"""Vault tests use disposable SQLite files and synthetic credentials."""

import json
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace

import pytest
from cryptography.fernet import InvalidToken
from sqlalchemy import event
from sqlalchemy.exc import IntegrityError

from src.core.crypto import KeyDerivationParams, encrypt
from src.core.otp import OTPAccount, OTPType
from src.core.vault import Vault, VaultError, VaultLockedError, VaultUnlockError
from src.storage.database import _get_engine, transaction
from src.storage.models import OTPAccountModel

OLD = "original-password"
NEW = "replacement-password"
ACCOUNT = OTPAccount("test", "Example", "user", "JBSWY3DPEHPK3PXP", github_token="test-token")
CONNECTION = {"login": "test-login", "token": "synthetic-credential"}


@pytest.fixture
def vault(tmp_path):
    instance = Vault(tmp_path / "vault.db")
    instance.create(OLD)
    instance.add_account(replace(ACCOUNT))
    instance.save_github_connection(**CONNECTION)
    return instance


def assert_credentials(instance):
    assert instance.get_all_accounts() == [ACCOUNT]
    assert instance.get_github_connection() == CONNECTION


@pytest.mark.parametrize("password", ["", "short", "        "])
def test_invalid_password_never_creates_or_rotates(tmp_path, vault, password):
    empty = Vault(tmp_path / "empty.db")
    with pytest.raises(VaultError):
        empty.create(password)
    assert not empty.is_unlocked and empty._load_meta() is None
    with pytest.raises(VaultError):
        vault.change_password(OLD, password)
    assert_credentials(vault)
    vault.lock()
    assert vault.unlock(OLD)


def test_change_checks_old_password_and_survives_restart(tmp_path, vault):
    generation = vault.session_id
    with pytest.raises(VaultUnlockError):
        vault.change_password("incorrect", NEW)
    assert vault.session_id == generation
    assert_credentials(vault)
    vault.change_password(OLD, NEW)
    assert vault.session_id != generation
    assert_credentials(vault)
    reopened = Vault(tmp_path / "vault.db")
    with pytest.raises(VaultUnlockError):
        reopened.unlock(OLD)
    assert not reopened.is_unlocked
    assert reopened.unlock(NEW)
    assert_credentials(reopened)


@pytest.mark.parametrize("stage", ["otp_accounts", "app_secrets", "vault_meta", "commit"])
def test_rotation_rolls_back_each_write_stage(tmp_path, vault, stage):
    path = tmp_path / "vault.db"
    engine = _get_engine(path)
    generation = vault.session_id

    def interrupt(connection, cursor, statement, *args):
        if statement.startswith(f"UPDATE {stage} "):
            raise OSError("interrupted write")

    def interrupt_commit(connection):
        raise OSError("interrupted write")

    hook = (
        ("commit", interrupt_commit) if stage == "commit" else ("before_cursor_execute", interrupt)
    )
    event.listen(engine, *hook)
    try:
        with pytest.raises(OSError, match="interrupted write"):
            vault.change_password(OLD, NEW)
    finally:
        event.remove(engine, *hook)

    assert vault.session_id == generation
    assert_credentials(vault)
    reopened = Vault(path)
    with pytest.raises(VaultUnlockError):
        reopened.unlock(NEW)
    assert reopened.unlock(OLD)
    assert_credentials(reopened)


def test_another_instance_cannot_write_with_a_stale_key(tmp_path, vault):
    stale = Vault(tmp_path / "vault.db")
    stale.unlock(OLD)
    vault.change_password(OLD, NEW)
    with pytest.raises(VaultLockedError):
        stale.add_account(replace(ACCOUNT, id="late"))
    assert not stale.is_unlocked
    assert_credentials(vault)


def test_concurrent_creation_selects_exactly_one_password(tmp_path):
    path = tmp_path / "concurrent.db"

    def create(password):
        instance = Vault(path)
        try:
            instance.create(password)
        except VaultError:
            assert not instance.is_unlocked
            return None
        return password

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(create, [OLD, NEW]))
    assert results.count(None) == 1
    assert Vault(path).unlock(next(password for password in results if password))


def test_pending_oauth_result_expires_on_relock(vault):
    generation = vault.session_id
    vault.lock()
    vault.unlock(OLD)
    with pytest.raises(VaultLockedError):
        vault.save_github_connection("late", "late-token", expected_session_id=generation)
    assert_credentials(vault)


def test_hotp_advance_is_atomic_and_persistent(tmp_path, vault):
    other = Vault(tmp_path / "vault.db")
    other.unlock(OLD)
    hotp = replace(ACCOUNT, id="hotp", otp_type=OTPType.HOTP, counter=5)
    vault.add_account(hotp)

    def advance(instance):
        try:
            return instance.advance_hotp("hotp", 5)
        except VaultError:
            return None

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(advance, [vault, other]))
    assert results.count(6) == results.count(None) == 1
    with pytest.raises(VaultError):
        vault.advance_hotp(ACCOUNT.id, 0)
    with pytest.raises(VaultError):
        vault.update_account(hotp)
    vault.lock()
    vault.unlock(OLD)
    assert vault.get_account("hotp").counter == 6
    assert vault.import_accounts([replace(hotp, id="older-backup")]) == 0


def test_input_validation_prevents_partial_writes(vault):
    invalid = replace(ACCOUNT, period=0)
    with pytest.raises(ValueError):
        vault.add_account(replace(invalid, id="bad"))
    with pytest.raises(ValueError):
        vault.update_account(invalid)
    batch = [replace(ACCOUNT, id="new", name="new"), invalid]
    with pytest.raises(ValueError):
        vault.preview_import(batch)
    with pytest.raises(ValueError):
        vault.import_accounts(batch)
    assert_credentials(vault)


def test_display_skips_invalid_rows_but_export_fails_closed(tmp_path, vault):
    vault.add_account(replace(ACCOUNT, id="bad-secret"))
    vault.add_account(replace(ACCOUNT, id="bad-period"))
    with transaction(tmp_path / "vault.db", write=True) as session:
        session.get(OTPAccountModel, "bad-secret").secret_encrypted = b"damaged"
        session.get(OTPAccountModel, "bad-period").period = 0
    assert vault.get_display_accounts() == ([replace(ACCOUNT, github_token=None)], 2)
    with pytest.raises((InvalidToken, ValueError)):
        vault.get_all_accounts()
    with pytest.raises((InvalidToken, ValueError)):
        vault.export_encrypted_backup(OLD)


def test_legacy_short_key_is_isolated_and_preserved(tmp_path, vault):
    with pytest.raises(ValueError, match="80 bits"):
        vault.add_account(replace(ACCOUNT, id="legacy", secret="MZXW6"))

    # Simulate a record written before the minimum-length rule existed.
    vault.add_account(replace(ACCOUNT, id="legacy"))
    ciphertext = encrypt(vault._ensure_unlocked(), "MZXW6")
    with transaction(tmp_path / "vault.db", write=True) as session:
        session.get(OTPAccountModel, "legacy").secret_encrypted = ciphertext
    vault.lock()
    vault.unlock(OLD)
    assert vault.get_display_accounts() == ([replace(ACCOUNT, github_token=None)], 1)
    with pytest.raises(ValueError, match="80 bits"):
        vault.export_encrypted_backup(OLD)
    with transaction(tmp_path / "vault.db") as session:
        assert session.get(OTPAccountModel, "legacy").secret_encrypted == ciphertext


def test_display_does_not_decrypt_or_erase_hidden_token(tmp_path, vault):
    accounts, skipped = vault.get_display_accounts()
    assert not skipped
    vault.update_account(replace(accounts[0], name="renamed"))
    assert vault.get_account(ACCOUNT.id).github_token == ACCOUNT.github_token
    with transaction(tmp_path / "vault.db", write=True) as session:
        session.get(OTPAccountModel, ACCOUNT.id).github_token_encrypted = b"damaged"
    assert vault.get_display_accounts()[1] == 0
    with pytest.raises(InvalidToken):
        vault.get_all_accounts()


def test_batch_previews_and_rechecks_duplicates(vault):
    new = replace(ACCOUNT, id="new", name="new")
    duplicate = replace(new, id="duplicate", name=" NEW ", secret=new.secret.lower())
    batch = [replace(ACCOUNT), new, duplicate]
    assert vault.preview_import(batch) == (1, 2)
    assert_credentials(vault)
    vault.add_account(replace(new, id="added-after-preview"))
    assert vault.import_accounts(batch) == 0
    assert len(vault.get_all_accounts()) == 2


def test_failed_batch_can_be_retried_without_partial_rows(vault):
    new = replace(ACCOUNT, id="new", name="new")
    conflicting_id = replace(ACCOUNT, name="different")
    with pytest.raises(IntegrityError):
        vault.import_accounts([new, conflicting_id])
    assert_credentials(vault)
    batch = [new, replace(conflicting_id, id="different")]
    assert vault.import_accounts(batch) == 2
    assert vault.import_accounts(batch) == 0
    assert len(vault.get_all_accounts()) == 3


def test_backup_decode_preview_restore_and_retry(vault, tmp_path):
    payload = vault.export_encrypted_backup("backup-password")
    target = Vault(tmp_path / "target.db")
    target.create(NEW)
    with pytest.raises(VaultError):
        target.decode_backup(payload, "wrong")
    decoded = target.decode_backup(payload, "backup-password")
    assert target.preview_import(decoded) == (1, 0)
    assert target.get_all_accounts() == []
    assert target.import_encrypted_backup(payload, "backup-password") == 1
    assert target.import_encrypted_backup(payload, "backup-password") == 0
    (restored,) = target.get_all_accounts()
    assert restored == replace(ACCOUNT, id=restored.id, github_token=None)
    assert target.get_github_connection() is None


@pytest.mark.parametrize(
    "overrides",
    [
        {"memory_cost": 65537},
        {"time_cost": 7},
        {"parallelism": 9},
        {"hash_len": 0},
        {"memory_cost": True},
        {"salt": "invalid"},
    ],
)
def test_invalid_backup_header_rejected_before_kdf(vault, monkeypatch, overrides):
    params = KeyDerivationParams.generate().to_dict() | overrides
    header = json.dumps(params).encode()
    data = len(header).to_bytes(4, "big") + header + b"truncated"
    monkeypatch.setattr("src.core.vault.derive_key", lambda *args: pytest.fail("unexpected KDF"))
    with pytest.raises(VaultError, match="header"):
        vault.decode_backup(data, "backup-password")
