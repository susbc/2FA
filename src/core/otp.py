"""TOTP/HOTP generation and verification.

Implements RFC 6238 (TOTP) and RFC 4226 (HOTP) using pyotp.
Reference: https://github.com/pyauth/pyotp
"""

from __future__ import annotations

import base64
import hashlib
import time
from dataclasses import dataclass, field
from enum import Enum

import pyotp


class OTPType(str, Enum):
    TOTP = "totp"
    HOTP = "hotp"


class Algorithm(str, Enum):
    SHA1 = "SHA1"
    SHA256 = "SHA256"
    SHA512 = "SHA512"


@dataclass
class OTPAccount:
    """Represents a single OTP account entry."""

    id: str                          # UUID
    issuer: str                      # e.g. "GitHub"
    name: str                        # e.g. "user@email.com"
    secret: str = field(repr=False)  # Never include secrets in object reprs.
    otp_type: OTPType = OTPType.TOTP
    algorithm: Algorithm = Algorithm.SHA1
    digits: int = 6
    period: int = 30                 # TOTP interval in seconds
    counter: int = 0                 # HOTP counter
    icon: str | None = None
    group: str = "Default"
    is_github: bool = False
    github_token: str | None = field(default=None, repr=False)
    notes: str | None = None

    def to_dict(self) -> dict:
        """Serialize to dict (secrets excluded)."""
        return {
            "id": self.id,
            "issuer": self.issuer,
            "name": self.name,
            "otp_type": self.otp_type.value,
            "algorithm": self.algorithm.value,
            "digits": self.digits,
            "period": self.period,
            "counter": self.counter,
            "icon": self.icon,
            "group": self.group,
            "is_github": self.is_github,
            "notes": self.notes,
        }


def validate_account(account: OTPAccount) -> None:
    """Check account data from any source and normalize unpadded Base32 in place."""
    if not isinstance(account.otp_type, OTPType) or not isinstance(account.algorithm, Algorithm):
        raise ValueError("Unsupported OTP type or algorithm")
    if not all(isinstance(s, str) for s in (account.id, account.name, account.issuer, account.group)):
        raise ValueError("Invalid account details")
    if not all(s is None or isinstance(s, str) for s in (account.notes, account.icon, account.github_token)):
        raise ValueError("Invalid account metadata")
    if not isinstance(account.is_github, bool):
        raise ValueError("Invalid GitHub flag")
    if type(account.digits) is not int or account.digits not in (6, 7, 8):
        raise ValueError("Digits must be 6, 7 or 8")
    if type(account.period) is not int or not 0 < account.period < 2**63:
        raise ValueError("Period must be a positive integer")
    if type(account.counter) is not int or not 0 <= account.counter < 2**63:
        raise ValueError("Counter must be a non-negative integer")
    account.secret = _normalize_secret(account.secret)


def _normalize_secret(value: str) -> str:
    """Keep validation consistent across PyOTP versions and input methods."""
    if not isinstance(value, str) or not value.isascii():
        raise ValueError("Invalid Base32 secret key")
    secret = "".join(value.split()).upper()
    if not secret:
        raise ValueError("Secret key is required")
    try:
        padded = secret if "=" in secret else secret + "=" * (-len(secret) % 8)
        decoded = base64.b32decode(padded)
    except ValueError:
        raise ValueError("Invalid Base32 secret key") from None
    if len(decoded) < 10:
        raise ValueError("Secret key must contain at least 80 bits (16 Base32 characters)")
    return base64.b32encode(decoded).decode("ascii").rstrip("=")


def _time_step(period: int, timestamp: int | None = None) -> int:
    """RFC 6238 uses HOTP with a counter derived from Unix time."""
    if type(period) is not int or period <= 0:
        raise ValueError("Period must be a positive integer")
    now = int(time.time()) if timestamp is None else timestamp
    if type(now) is not int or now < 0:
        raise ValueError("Timestamp must be a non-negative integer")
    return now // period


class OTPService:
    """OTP generation and verification service.

    Wraps pyotp to provide a clean interface for TOTP and HOTP operations.
    GitHub uses standard TOTP with SHA1, 6 digits, 30-second period.
    """

    @staticmethod
    def generate_secret(length: int = 32) -> str:
        """Generate a random Base32-encoded secret key.

        Args:
            length: Number of Base32 characters (default 32 = 160 bits).

        Returns:
            Base32-encoded secret string.
        """
        return pyotp.random_base32(length)

    @staticmethod
    def _build_hotp(
        secret: str,
        algorithm: str = "SHA1",
        digits: int = 6,
    ) -> pyotp.HOTP:
        """Build a pyotp.HOTP instance with the given parameters."""
        return pyotp.HOTP(
            _normalize_secret(secret),
            digits=digits,
            digest=getattr(hashlib, Algorithm(algorithm.upper()).value.lower()),
        )

    @classmethod
    def generate_totp(
        cls,
        secret: str,
        algorithm: str = "SHA1",
        digits: int = 6,
        period: int = 30,
        *,
        timestamp: int | None = None,
    ) -> str:
        """Generate the current TOTP code.

        Args:
            secret: Base32-encoded secret key.
            algorithm: Hash algorithm (SHA1/SHA256/SHA512).
            digits: Number of digits in the code.
            period: Time step in seconds.
            timestamp: Unix seconds, defaulting to the current time.

        Returns:
            Current OTP code string (e.g. "492039").
        """
        # Explicit steps also support providers with periods above PyOTP's
        # TOTP constructor limit and avoid local-time conversions on older releases.
        return cls.generate_hotp(secret, _time_step(period, timestamp), algorithm, digits)

    @classmethod
    def verify_totp(
        cls,
        secret: str,
        code: str,
        algorithm: str = "SHA1",
        digits: int = 6,
        period: int = 30,
        window: int = 1,
    ) -> bool:
        """Verify a TOTP code.

        Args:
            secret: Base32-encoded secret key.
            code: The code to verify.
            algorithm: Hash algorithm.
            digits: Number of digits.
            period: Time step in seconds.
            window: Number of time steps to check before/after current.

        Returns:
            True if the code is valid.
        """
        step = _time_step(period)
        start = max(0, step - window)
        return cls.verify_hotp(secret, code, start, algorithm, digits, window=step + window - start)

    @classmethod
    def generate_hotp(
        cls,
        secret: str,
        counter: int,
        algorithm: str = "SHA1",
        digits: int = 6,
    ) -> str:
        """Generate an HOTP code for the given counter value."""
        hotp = cls._build_hotp(secret, algorithm, digits)
        return hotp.at(counter)

    @classmethod
    def verify_hotp(
        cls,
        secret: str,
        code: str,
        counter: int,
        algorithm: str = "SHA1",
        digits: int = 6,
        window: int = 10,
    ) -> bool:
        """Verify an HOTP code.

        Checks the code against counter and counter+1..counter+window
        to allow for slight counter drift.
        """
        hotp = cls._build_hotp(secret, algorithm, digits)
        # pyotp HOTP.verify doesn't support valid_window, so check manually
        for i in range(counter, counter + window + 1):
            if hotp.verify(code, counter=i):
                return True
        return False

    @staticmethod
    def get_remaining_seconds(period: int = 30) -> int:
        """Get the number of seconds remaining in the current TOTP period.

        Args:
            period: Time step in seconds.

        Returns:
            Seconds remaining (1 to period, inclusive).
        """
        if period <= 0:
            raise ValueError("Period must be a positive integer")
        return period - int(time.time()) % period

    @classmethod
    def generate_for_account(cls, account: OTPAccount, *, timestamp: int | None = None) -> str:
        """Generate the current OTP code for an account.

        Args:
            account: The OTPAccount to generate a code for.
            timestamp: The same tick used for the displayed countdown.

        Returns:
            Current OTP code string.
        """
        if account.otp_type == OTPType.TOTP:
            return cls.generate_totp(
                account.secret,
                account.algorithm.value,
                account.digits,
                account.period,
                timestamp=timestamp,
            )
        else:
            return cls.generate_hotp(
                account.secret,
                account.counter,
                account.algorithm.value,
                account.digits,
            )

    @classmethod
    def verify_for_account(cls, account: OTPAccount, code: str) -> bool:
        """Verify an OTP code against an account.

        Args:
            account: The OTPAccount to verify against.
            code: The code to verify.

        Returns:
            True if the code is valid.
        """
        if account.otp_type == OTPType.TOTP:
            return cls.verify_totp(
                account.secret,
                code,
                account.algorithm.value,
                account.digits,
                account.period,
            )
        else:
            return cls.verify_hotp(
                account.secret,
                code,
                account.counter,
                account.algorithm.value,
                account.digits,
            )
