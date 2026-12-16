"""Encrypted SQLite vault for OTP accounts and GitHub credentials."""

from __future__ import annotations

import json
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from threading import RLock

from cryptography.fernet import Fernet, InvalidToken
from sqlalchemy.orm import defer
from sqlmodel import Session, select

from src.core.crypto import (
    KeyDerivationParams,
    create_fernet,
    decrypt,
    derive_key,
    encrypt,
    generate_verification_token,
    verify_master_key,
)
from src.core.otp import Algorithm, OTPAccount, OTPType, validate_account
from src.core.uri_parser import parse_otpauth_uri, to_provisioning_uri
from src.storage.database import init_db, transaction
from src.storage.models import AppSecretModel, OTPAccountModel, VaultMeta
from src.utils.export_import import export_json, import_json


class VaultError(Exception):
    """Base vault exception."""


class VaultLockedError(VaultError):
    """Raised when accessing a locked vault."""


class VaultUnlockError(VaultError):
    """Raised when the supplied password is incorrect."""


def validate_master_password(password: str) -> None:
    """Apply the same policy to new vaults and password changes."""
    if not isinstance(password, str) or len(password) < 8 or not password.strip():
        raise VaultError("Password must be at least 8 characters and cannot be blank.")


def _verified_key(password: str, meta: VaultMeta) -> Fernet:
    params = KeyDerivationParams.from_dict(json.loads(meta.hash_params))
    candidate = create_fernet(derive_key(password, params))
    if not verify_master_key(candidate, meta.verification_token):
        raise VaultUnlockError("Incorrect password.")
    return candidate


def _account_fields(account: OTPAccount, fernet: Fernet) -> dict:
    """Serialize the account without writing plaintext credentials."""
    validate_account(account)
    fields = account.to_dict()
    fields["secret_encrypted"] = encrypt(fernet, account.secret)
    fields["github_token_encrypted"] = (
        encrypt(fernet, account.github_token) if account.github_token else None
    )
    return fields


def _identity(account: OTPAccount) -> tuple:
    """Ignore mutable labels like group and never rewind a stored HOTP counter."""
    return (
        account.issuer.strip().casefold(),
        account.name.strip().casefold(),
        account.secret,
        account.otp_type,
        account.algorithm,
        account.digits,
        account.period if account.otp_type == OTPType.TOTP else None,
    )


class Vault:
    """Keep a single unlocked session and serialize key changes with database use."""

    def __init__(self, db_path: Path):
        self._db_path = db_path
        self._fernet: Fernet | None = None
        self._mutex = RLock()
        self._session_id = 0
        init_db(db_path)

    @property
    def is_unlocked(self) -> bool:
        with self._mutex:
            return self._fernet is not None

    @property
    def session_id(self) -> int:
        """Generation for discarding asynchronous results after session changes."""
        with self._mutex:
            return self._session_id

    def _ensure_unlocked(self) -> Fernet:
        if self._fernet is None:
            raise VaultLockedError("Vault is locked. Call unlock() first.")
        return self._fernet

    def _load_meta(self) -> dict | None:
        """Read vault configuration for the lock screen."""
        with transaction(self._db_path) as session:
            meta = session.get(VaultMeta, 1)
            if meta is None:
                return None
            return {
                "hash_params": json.loads(meta.hash_params),
                "verification_token": meta.verification_token,
                "version": meta.version,
            }

    @contextmanager
    def _session(self, *, write: bool = False) -> Iterator[tuple[Session, Fernet]]:
        """Check the active key within the transaction, including across processes."""
        with self._mutex:
            fernet = self._ensure_unlocked()
            with transaction(self._db_path, write=write) as session:
                meta = session.get(VaultMeta, 1)
                if meta is None or not verify_master_key(fernet, meta.verification_token):
                    self.lock()
                    raise VaultLockedError("Vault changed. Unlock the vault again.")
                yield session, fernet

    def create(self, password: str) -> None:
        """Publish a new key only after its verification metadata commits."""
        validate_master_password(password)
        with self._mutex:
            with transaction(self._db_path, write=True) as session:
                if session.get(VaultMeta, 1) is not None:
                    raise VaultError("Vault already exists. Use unlock() instead.")
                params = KeyDerivationParams.generate()
                fernet = create_fernet(derive_key(password, params))
                session.add(
                    VaultMeta(
                        salt=params.salt,
                        hash_params=json.dumps(params.to_dict()),
                        verification_token=generate_verification_token(fernet),
                    )
                )
            self._fernet = fernet
            self._session_id += 1

    def unlock(self, password: str) -> bool:
        """Verify before installing a key, including for legacy vault passwords."""
        with self._mutex:
            with transaction(self._db_path) as session:
                meta = session.get(VaultMeta, 1)
                if meta is None:
                    raise VaultError("Vault does not exist. Call create() first.")
                candidate = _verified_key(password, meta)
            self._fernet = candidate
            self._session_id += 1
            return True

    def lock(self) -> None:
        """Drop the key and invalidate any pending work for the old session."""
        with self._mutex:
            self._fernet = None
            self._session_id += 1

    def change_password(self, old_password: str, new_password: str) -> None:
        """Re-encrypt all secrets and replace the verification token atomically."""
        with self._mutex:
            with self._session(write=True) as (session, current):
                validate_master_password(new_password)
                meta = session.get(VaultMeta, 1)
                _verified_key(old_password, meta)
                params = KeyDerivationParams.generate()
                replacement = create_fernet(derive_key(new_password, params))

                def reencrypt(value: bytes) -> bytes:
                    return replacement.encrypt(current.decrypt(value))

                for account in session.exec(select(OTPAccountModel)):
                    account.secret_encrypted = reencrypt(account.secret_encrypted)
                    if account.github_token_encrypted is not None:
                        account.github_token_encrypted = reencrypt(account.github_token_encrypted)
                session.flush()
                for secret in session.exec(select(AppSecretModel)):
                    secret.value_encrypted = reencrypt(secret.value_encrypted)
                    secret.updated_at = datetime.now(timezone.utc)
                session.flush()
                meta.salt = params.salt
                meta.hash_params = json.dumps(params.to_dict())
                meta.verification_token = generate_verification_token(replacement)

            # Keep lock() and other operations out of the commit/key-swap gap.
            self._fernet = replacement
            self._session_id += 1

    def add_account(self, account: OTPAccount) -> str:
        """Validate and encrypt a single account before storing it."""
        with self._session(write=True) as (session, fernet):
            session.add(OTPAccountModel(**_account_fields(account, fernet)))
        return account.id

    def get_account(self, account_id: str) -> OTPAccount | None:
        with self._session() as (session, fernet):
            model = session.get(OTPAccountModel, account_id)
            return self._decrypt_model(model, fernet) if model else None

    def get_all_accounts(self) -> list[OTPAccount]:
        """Strict read for exports. Any unreadable account aborts the operation."""
        with self._session() as (session, fernet):
            return [
                self._decrypt_model(model, fernet)
                for model in session.exec(select(OTPAccountModel))
            ]

    @classmethod
    def _display_accounts(cls, session: Session, fernet: Fernet) -> tuple[list[OTPAccount], int]:
        accounts = []
        skipped = 0
        query = select(OTPAccountModel).options(
            defer(OTPAccountModel.github_token_encrypted),
            defer(OTPAccountModel.created_at),
            defer(OTPAccountModel.updated_at),
        )
        for model in session.exec(query):
            try:
                accounts.append(cls._decrypt_model(model, fernet, include_token=False))
            except (InvalidToken, ValueError, TypeError):
                skipped += 1
        return accounts, skipped

    def get_display_accounts(self) -> tuple[list[OTPAccount], int]:
        """Omit OAuth tokens and count damaged records without blocking healthy ones."""
        with self._session() as (session, fernet):
            return self._display_accounts(session, fernet)

    def update_account(self, account: OTPAccount) -> None:
        with self._session(write=True) as (session, fernet):
            model = session.get(OTPAccountModel, account.id)
            if model is None:
                raise VaultError(f"Account not found: {account.id}")
            fields = _account_fields(account, fernet)
            if (
                model.otp_type == OTPType.HOTP.value
                and account.otp_type == OTPType.HOTP
                and account.counter < model.counter
            ):
                raise VaultError("HOTP counter has advanced. Reload the account.")
            if account.github_token is None:
                # A display copy deliberately omits this credential.
                fields.pop("github_token_encrypted")
            for field, value in fields.items():
                setattr(model, field, value)
            model.updated_at = datetime.now(timezone.utc)

    def advance_hotp(self, account_id: str, expected_counter: int) -> int:
        """Advance once if the displayed counter is still current."""
        with self._session(write=True) as (session, _):
            model = session.get(OTPAccountModel, account_id)
            if model is None or model.otp_type != OTPType.HOTP.value:
                raise VaultError("HOTP account not found.")
            if type(expected_counter) is not int or model.counter != expected_counter:
                raise VaultError("HOTP counter has changed. Reload the account.")
            if not 0 <= expected_counter < 2**63 - 1:
                raise VaultError("HOTP counter is out of range.")
            model.counter = expected_counter + 1
            model.updated_at = datetime.now(timezone.utc)
            return model.counter

    def delete_account(self, account_id: str) -> bool:
        with self._session(write=True) as (session, _):
            model = session.get(OTPAccountModel, account_id)
            if model is None:
                return False
            session.delete(model)
            return True

    def import_from_uri(self, uri: str) -> OTPAccount:
        account = parse_otpauth_uri(uri)
        self.add_account(account)
        return account

    def export_uri_list(self) -> list[str]:
        return [to_provisioning_uri(acc) for acc in self.get_all_accounts()]

    def export_encrypted_backup(self, backup_password: str) -> bytes:
        """Encrypt account JSON with an independent password and a fresh salt."""
        if not backup_password:
            raise VaultError("Backup password is required.")
        plaintext = export_json(self.get_all_accounts()).encode("utf-8")
        params = KeyDerivationParams.generate()
        fernet = create_fernet(derive_key(backup_password, params))
        header = json.dumps(params.to_dict()).encode("utf-8")
        return len(header).to_bytes(4, "big") + header + fernet.encrypt(plaintext)

    def decode_backup(self, data: bytes, backup_password: str) -> list[OTPAccount]:
        """Read the original length-prefixed backup format without writing accounts."""
        with self._mutex:
            self._ensure_unlocked()
            size = int.from_bytes(data[:4], "big")
            if not 0 < size <= 4096 or len(data) <= size + 4:
                raise VaultError("Invalid backup header.")
            try:
                header = json.loads(data[4 : 4 + size])
                params = KeyDerivationParams.from_dict(header)
            except (ValueError, RecursionError) as exc:
                raise VaultError("Invalid backup header.") from exc
            fernet = create_fernet(derive_key(backup_password, params))
            try:
                plaintext = fernet.decrypt(data[4 + size :]).decode("utf-8")
            except InvalidToken as exc:
                raise VaultError("Incorrect backup password or damaged backup.") from exc
            return import_json(plaintext)

    @classmethod
    def _new_accounts(
        cls, session: Session, fernet: Fernet, accounts: list[OTPAccount]
    ) -> list[OTPAccount]:
        for account in accounts:
            validate_account(account)
        existing, _ = cls._display_accounts(session, fernet)
        seen = {_identity(account) for account in existing}
        new = []
        for account in accounts:
            identity = _identity(account)
            if identity not in seen:
                new.append(account)
                seen.add(identity)
        return new

    def preview_import(self, accounts: list[OTPAccount]) -> tuple[int, int]:
        """Count new and duplicate accounts, including repeats within a batch."""
        with self._session() as (session, fernet):
            count = len(self._new_accounts(session, fernet, accounts))
            return count, len(accounts) - count

    def import_accounts(self, accounts: list[OTPAccount]) -> int:
        """Recheck duplicates under the write lock, then commit the entire batch."""
        with self._session(write=True) as (session, fernet):
            new = self._new_accounts(session, fernet, accounts)
            for account in new:
                session.add(OTPAccountModel(**_account_fields(account, fernet)))
            return len(new)

    def import_encrypted_backup(self, data: bytes, backup_password: str) -> int:
        with self._mutex:
            return self.import_accounts(self.decode_backup(data, backup_password))

    def save_github_connection(
        self, login: str, token: str, *, expected_session_id: int | None = None
    ) -> None:
        """Persist a connection only if its login still belongs to this session."""
        with self._session(write=True) as (session, fernet):
            if expected_session_id is not None and expected_session_id != self._session_id:
                raise VaultLockedError("Vault session has changed.")
            encrypted = encrypt(fernet, json.dumps({"login": login, "token": token}))
            model = session.get(AppSecretModel, "github_connection")
            if model is None:
                session.add(AppSecretModel(key="github_connection", value_encrypted=encrypted))
            else:
                model.value_encrypted = encrypted
                model.updated_at = datetime.now(timezone.utc)

    def get_github_connection(self) -> dict[str, str] | None:
        with self._session() as (session, fernet):
            model = session.get(AppSecretModel, "github_connection")
            if model is None:
                return None
            return json.loads(decrypt(fernet, model.value_encrypted))

    def clear_github_connection(self) -> None:
        with self._session(write=True) as (session, _):
            model = session.get(AppSecretModel, "github_connection")
            if model is not None:
                session.delete(model)

    @staticmethod
    def _decrypt_model(
        model: OTPAccountModel, fernet: Fernet, *, include_token: bool = True
    ) -> OTPAccount:
        github_token = None
        if include_token and model.github_token_encrypted is not None:
            github_token = decrypt(fernet, model.github_token_encrypted)
        account = OTPAccount(
            id=model.id,
            issuer=model.issuer,
            name=model.name,
            secret=decrypt(fernet, model.secret_encrypted),
            otp_type=OTPType(model.otp_type),
            algorithm=Algorithm(model.algorithm),
            digits=model.digits,
            period=model.period,
            counter=model.counter,
            icon=model.icon,
            group=model.group,
            is_github=model.is_github,
            github_token=github_token,
            notes=model.notes,
        )
        validate_account(account)
        return account
