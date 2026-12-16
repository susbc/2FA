"""Tests for OTP generation and verification."""

import base64

import pytest

from src.core.otp import Algorithm, OTPAccount, OTPService, OTPType, validate_account


class TestTOTP:
    """Test TOTP generation and verification."""

    def test_generate_secret(self):
        secret = OTPService.generate_secret()
        assert len(secret) >= 32
        assert secret.isalnum() or all(c in "ABCDEFGHIJKLMNOPQRSTUVWXYZ234567=" for c in secret)

    def test_generate_totp(self):
        secret = "JBSWY3DPEHPK3PXPJBSWY3DPEHPK3PXP"
        code = OTPService.generate_totp(secret)
        assert len(code) == 6
        assert code.isdigit()

    def test_verify_totp(self):
        secret = "JBSWY3DPEHPK3PXPJBSWY3DPEHPK3PXP"
        code = OTPService.generate_totp(secret)
        assert OTPService.verify_totp(secret, code) is True

    def test_verify_totp_wrong_code(self, monkeypatch):
        monkeypatch.setattr("src.core.otp.time.time", lambda: 1234567890)
        secret = "JBSWY3DPEHPK3PXPJBSWY3DPEHPK3PXP"
        assert OTPService.verify_totp(secret, "000000") is False

    def test_totp_with_sha256(self):
        secret = "JBSWY3DPEHPK3PXPJBSWY3DPEHPK3PXP"
        code = OTPService.generate_totp(secret, algorithm="SHA256")
        assert len(code) == 6
        assert OTPService.verify_totp(secret, code, algorithm="SHA256") is True

    def test_totp_with_sha512(self):
        secret = "JBSWY3DPEHPK3PXPJBSWY3DPEHPK3PXP"
        code = OTPService.generate_totp(secret, algorithm="SHA512")
        assert len(code) == 6
        assert OTPService.verify_totp(secret, code, algorithm="SHA512") is True

    def test_totp_custom_digits(self):
        secret = "JBSWY3DPEHPK3PXPJBSWY3DPEHPK3PXP"
        code = OTPService.generate_totp(secret, digits=8)
        assert len(code) == 8
        assert OTPService.verify_totp(secret, code, digits=8) is True

    @pytest.mark.parametrize("timestamp,expected", [(59.9, 1), (60, 30), (61, 29)])
    def test_totp_remaining_seconds(self, monkeypatch, timestamp, expected):
        monkeypatch.setattr("src.core.otp.time.time", lambda: timestamp)
        assert OTPService.get_remaining_seconds(period=30) == expected

    def test_totp_github_params(self):
        """Test with GitHub's standard TOTP parameters."""
        secret = "JBSWY3DPEHPK3PXPJBSWY3DPEHPK3PXP"
        # GitHub uses SHA1, 6 digits, 30s period
        code = OTPService.generate_totp(secret, algorithm="SHA1", digits=6, period=30)
        assert len(code) == 6
        assert OTPService.verify_totp(secret, code, algorithm="SHA1", digits=6, period=30) is True

    @pytest.mark.parametrize(
        ("algorithm", "length", "expected"),
        [("SHA1", 20, "94287082"), ("SHA256", 32, "46119246"), ("SHA512", 64, "90693936")],
    )
    def test_rfc6238_vectors_at_59_seconds(self, algorithm, length, expected):
        secret = base64.b32encode((b"1234567890" * 7)[:length]).decode()
        assert OTPService.generate_totp(secret, algorithm, digits=8, timestamp=59) == expected

    @pytest.mark.parametrize("period", [30, 120, 121, 300, 2**63 - 1])
    def test_step_boundaries_and_symmetric_verification(self, monkeypatch, period):
        secret = "GEZDGNBVGY3TQOJQGEZDGNBVGY3TQOJQ"
        account = OTPAccount("id", "Example", "Test", secret, period=period)
        validate_account(account)
        assert OTPService.generate_for_account(account, timestamp=period - 1) == "755224"
        assert OTPService.generate_for_account(account, timestamp=period) == "287082"
        monkeypatch.setattr("src.core.otp.time.time", lambda: period)
        assert OTPService.verify_for_account(account, "287082")
        assert OTPService.verify_for_account(account, "755224")
        assert OTPService.verify_for_account(account, "359152")
        assert not OTPService.verify_for_account(account, "969429")
        assert not OTPService.verify_totp(secret, "755224", period=period, window=0)
        monkeypatch.setattr("src.core.otp.time.time", lambda: period - 1)
        assert OTPService.verify_for_account(account, "755224")
        assert not OTPService.verify_for_account(account, "359152")

    @pytest.mark.parametrize("period", [0, -1, True])
    def test_generation_and_verification_reject_invalid_period(self, period):
        secret = "GEZDGNBVGY3TQOJQGEZDGNBVGY3TQOJQ"
        with pytest.raises(ValueError, match="Period"):
            OTPService.generate_totp(secret, period=period)
        with pytest.raises(ValueError, match="Period"):
            OTPService.verify_totp(secret, "123456", period=period)


class TestHOTP:
    """Test HOTP generation and verification."""

    def test_generate_hotp(self):
        secret = "JBSWY3DPEHPK3PXPJBSWY3DPEHPK3PXP"
        code = OTPService.generate_hotp(secret, counter=0)
        assert len(code) == 6
        assert code.isdigit()

    def test_hotp_counter_increments(self):
        secret = "JBSWY3DPEHPK3PXPJBSWY3DPEHPK3PXP"
        code0 = OTPService.generate_hotp(secret, counter=0)
        code1 = OTPService.generate_hotp(secret, counter=1)
        assert code0 != code1

    def test_verify_hotp(self):
        secret = "JBSWY3DPEHPK3PXPJBSWY3DPEHPK3PXP"
        code = OTPService.generate_hotp(secret, counter=5)
        assert OTPService.verify_hotp(secret, code, counter=5) is True


class TestOTPAccount:
    """Test OTPAccount model."""

    def test_create_account(self):
        account = OTPAccount(
            id="test-1",
            issuer="GitHub",
            name="user@example.com",
            secret="JBSWY3DPEHPK3PXPJBSWY3DPEHPK3PXP",
        )
        assert account.issuer == "GitHub"
        assert account.otp_type == OTPType.TOTP
        assert account.algorithm == Algorithm.SHA1
        assert account.is_github is False

    def test_github_account(self):
        account = OTPAccount(
            id="test-2",
            issuer="GitHub",
            name="user@example.com",
            secret="JBSWY3DPEHPK3PXPJBSWY3DPEHPK3PXP",
            is_github=True,
        )
        assert account.is_github is True

    def test_generate_for_account(self):
        account = OTPAccount(
            id="test-3",
            issuer="GitHub",
            name="user@example.com",
            secret="JBSWY3DPEHPK3PXPJBSWY3DPEHPK3PXP",
        )
        code = OTPService.generate_for_account(account)
        assert len(code) == 6

    def test_to_dict_excludes_secret(self):
        account = OTPAccount(
            id="test-4",
            issuer="GitHub",
            name="user@example.com",
            secret="JBSWY3DPEHPK3PXPJBSWY3DPEHPK3PXP",
        )
        d = account.to_dict()
        assert "secret" not in d
        assert d["issuer"] == "GitHub"


@pytest.mark.parametrize("field,value", [
    ("secret", "X"), ("secret", "!!!"), ("secret", "======"), ("secret", "   "),
    ("secret", None), ("period", 0), ("period", True), ("digits", 9), ("digits", 6.0),
    ("counter", -1), ("counter", 2**63), ("issuer", None), ("notes", []),
])
def test_reject_bad_account_data(field, value):
    account = OTPAccount("id", "Example", "Test", "JBSWY3DPEHPK3PXPJBSWY3DPEHPK3PXP")
    setattr(account, field, value)
    with pytest.raises(ValueError):
        validate_account(account)


def test_normalize_whitespace_case_and_padding():
    account = OTPAccount("id", "Example", "Test", "gE zdgnbvgy3tqojqge====== ")
    validate_account(account)
    assert account.secret == "GEZDGNBVGY3TQOJQGE"


def test_minimum_secret_length_is_based_on_decoded_bytes():
    # 9 bytes padded to 16 Base32 characters still fall below the minimum.
    short = base64.b32encode(b"123456789").decode()
    account = OTPAccount("id", "Example", "Test", short)
    with pytest.raises(ValueError, match="80 bits"):
        validate_account(account)
    with pytest.raises(ValueError, match="80 bits"):
        OTPService.generate_for_account(account)
    account.secret = base64.b32encode(b"1234567890").decode()
    validate_account(account)


def test_known_hotp_sequence():
    key = "GEZDGNBVGY3TQOJQGEZDGNBVGY3TQOJQ"
    assert [OTPService.generate_hotp(key, i) for i in range(3)] == [
        "755224", "287082", "359152"
    ]
