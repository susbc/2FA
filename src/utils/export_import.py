"""Convert between accounts, otpauth URI lists and plaintext JSON backups."""

from __future__ import annotations

import json
import uuid

from src.core.otp import Algorithm, OTPAccount, OTPType, validate_account
from src.core.uri_parser import parse_otpauth_uri, to_provisioning_uri


def export_uri_list(accounts: list[OTPAccount]) -> str:
    return "\n".join(to_provisioning_uri(acc) for acc in accounts)


def import_uri_list(text: str, *, strict: bool = False) -> list[OTPAccount]:
    """Use strict mode for all-or-nothing imports. Never echo a URI in an error."""
    accounts = []
    for number, line in enumerate(text.splitlines(), start=1):
        if not line.strip():
            continue
        try:
            accounts.append(parse_otpauth_uri(line.strip()))
        except ValueError:
            if strict:
                raise ValueError(f"Invalid account on line {number}") from None
    return accounts


def export_json(accounts: list[OTPAccount]) -> str:
    """Export OTP data without internal IDs or GitHub access tokens."""
    data = []
    for account in accounts:
        item = account.to_dict()
        del item["id"]
        item["secret"] = account.secret
        data.append(item)
    return json.dumps(data, indent=2)


def _parse_entries(entries: list) -> list[OTPAccount]:
    accounts = []
    for index, item in enumerate(entries, start=1):
        try:
            if not isinstance(item, dict):
                raise ValueError
            account = OTPAccount(
                id=str(uuid.uuid4()),
                issuer=item.get("issuer", ""),
                name=item.get("name", ""),
                secret=item["secret"],
                otp_type=OTPType(item.get("otp_type", "totp")),
                algorithm=Algorithm(item.get("algorithm", "SHA1")),
                digits=item.get("digits", 6),
                period=item.get("period", 30),
                counter=item.get("counter", 0),
                group=item.get("group", "Default"),
                is_github=item.get("is_github", False),
                notes=item.get("notes"),
                icon=item.get("icon"),
            )
            validate_account(account)
        except (ValueError, KeyError, TypeError):
            raise ValueError(f"Invalid account at position {index}") from None
        accounts.append(account)
    return accounts


def import_json(text: str) -> list[OTPAccount]:
    """Parse the entire input before returning any accounts to the caller."""
    data = json.loads(text)
    if isinstance(data, dict) and "db" in data:
        return import_aegis_backup(data)
    if not isinstance(data, list):
        raise ValueError("Expected a JSON account list")
    return _parse_entries(data)


def import_aegis_backup(json_data: dict, password: str | None = None) -> list[OTPAccount]:
    """Import unencrypted Aegis entries, including legacy numeric algorithms."""
    db = json_data.get("db", {})
    if not isinstance(db, dict) or not isinstance(db.get("entries", []), list):
        raise ValueError("Expected an unencrypted Aegis backup")
    converted = []
    for entry in db.get("entries", []):
        if not isinstance(entry, dict) or not isinstance(entry.get("info"), dict):
            raise ValueError("Invalid Aegis account")
        info = entry["info"]
        algo = info.get("algo", "SHA1")
        if type(algo) is int:
            algo = {0: "SHA1", 1: "SHA256", 2: "SHA512"}.get(algo)
        issuer = entry.get("issuer") or ""
        converted.append({
            "issuer": issuer,
            "name": entry.get("name", ""),
            "secret": info.get("secret"),
            "otp_type": entry.get("type"),
            "algorithm": str(algo).upper(),
            "digits": info.get("digits", 6),
            "period": info.get("period", 30),
            "counter": info.get("counter", 0),
            "group": entry.get("group") or "Default",
            "is_github": str(issuer).lower() in ("github", "github.com"),
        })
    return _parse_entries(converted)
