"""otpauth:// URI parsing and generation.

Implements the Key URI Format specification used by Google Authenticator
and other TOTP/HOTP apps.

Format: otpauth://TYPE/LABEL?PARAMETERS
  - TYPE: "totp" or "hotp"
  - LABEL: "issuer:account" or just "account"
  - PARAMETERS: secret, issuer, algorithm, digits, period, counter

Reference: https://github.com/google/google-authenticator/wiki/Key-Uri-Format
"""

from __future__ import annotations

import uuid
from urllib.parse import parse_qs, quote, unquote, urlparse

from src.core.otp import Algorithm, OTPAccount, OTPType, validate_account


def _parse_label(path: str, issuer: str | None) -> tuple[str, str]:
    """Distinguish an encoded separator from a colon inside an exported name."""
    # Older exports left slashes unescaped. Only the first slash belongs to the URI.
    raw = path.removeprefix("/")
    if not path or (not raw and issuer is None):
        raise ValueError("Missing account label")

    label = unquote(raw)
    if issuer and label.startswith(f"{issuer}:"):
        return issuer, label[len(issuer) + 1 :]

    # Our exporter escapes each part separately and uses a literal delimiter.
    # Other authenticators may encode the entire label, including the delimiter.
    if ":" in raw:
        prefix, name = raw.split(":", 1)
        return issuer if issuer is not None else unquote(prefix), unquote(name)
    if issuer is None and ":" in label:
        prefix, name = label.split(":", 1)
        return prefix, name
    # An explicit empty issuer is meaningful for names such as "team:alice".
    return issuer or "", label


def parse_otpauth_uri(uri: str) -> OTPAccount:
    """Parse an otpauth:// URI into an OTPAccount.

    Args:
        uri: The otpauth:// URI string.

    Returns:
        Parsed OTPAccount instance.

    Raises:
        ValueError: If the URI is malformed or missing required fields.
    """
    if not uri.startswith("otpauth://"):
        raise ValueError(f"Invalid URI scheme, expected otpauth://, got: {uri[:20]}")

    parsed = urlparse(uri)

    # Parse type (totp or hotp)
    otp_type_str = parsed.hostname  # "totp" or "hotp"
    if otp_type_str not in ("totp", "hotp"):
        raise ValueError(f"Invalid OTP type: {otp_type_str}")
    otp_type = OTPType(otp_type_str)

    params = parse_qs(parsed.query, keep_blank_values=True)
    issuer, account_name = _parse_label(parsed.path, params.get("issuer", [None])[0])

    # Required: secret
    secret = params.get("secret", [None])[0]
    if not secret:
        raise ValueError("Missing required parameter: secret")

    # Optional parameters
    algorithm_str = params.get("algorithm", ["SHA1"])[0].upper()
    digits = int(params.get("digits", ["6"])[0])
    period = int(params.get("period", ["30"])[0])
    counter = int(params.get("counter", ["0"])[0])

    # Validate algorithm
    try:
        algorithm = Algorithm(algorithm_str)
    except ValueError:
        raise ValueError(f"Unsupported algorithm: {algorithm_str}") from None

    # Detect GitHub accounts
    is_github = issuer.lower() in ("github", "github.com") or "github" in account_name.lower()

    account = OTPAccount(
        id=str(uuid.uuid4()),
        issuer=issuer,
        name=account_name,
        secret=secret,
        otp_type=otp_type,
        algorithm=algorithm,
        digits=digits,
        period=period,
        counter=counter,
        is_github=is_github,
    )
    validate_account(account)
    return account


def to_provisioning_uri(
    account: OTPAccount,
    include_issuer_in_label: bool = True,
) -> str:
    """Generate an otpauth:// provisioning URI from an OTPAccount.

    Args:
        account: The OTPAccount to convert.
        include_issuer_in_label: Whether to include issuer in the label path.

    Returns:
        otpauth:// URI string compatible with authenticator apps.
    """
    # Build label
    label = quote(account.name, safe="")
    if include_issuer_in_label and account.issuer:
        label = f"{quote(account.issuer, safe='')}:{label}"

    # Build query parameters
    params = {
        "secret": account.secret,
        "issuer": account.issuer,
        "algorithm": account.algorithm.value,
        "digits": str(account.digits),
    }

    if account.otp_type == OTPType.TOTP:
        params["period"] = str(account.period)
    else:
        params["counter"] = str(account.counter)

    query = "&".join(f"{k}={quote(v)}" for k, v in params.items())

    return f"otpauth://{account.otp_type.value}/{label}?{query}"
