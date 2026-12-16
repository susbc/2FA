"""Desktop QR decoding is a required part of the test suite."""

import base64
import sys
from types import SimpleNamespace
from unittest.mock import Mock

from src.core.qr import (
    generate_qr_data_uri,
    generate_qr_file,
    scan_qr_from_bytes,
    scan_qr_from_image,
)

URI = "otpauth://totp/GitHub:user@example.com?secret=JBSWY3DPEHPK3PXP&issuer=GitHub"


def _png_bytes(uri: str) -> bytes:
    data_uri = generate_qr_data_uri(uri)
    assert data_uri.startswith("data:image/png;base64,")
    return base64.b64decode(data_uri.split(",", 1)[1])


def test_generate_data_uri_is_png():
    assert generate_qr_data_uri(URI).startswith("data:image/png;base64,")


def test_generate_file_writes_png(tmp_path):
    path = tmp_path / "code.png"
    generate_qr_file(URI, path)
    assert path.exists() and path.read_bytes()[:8] == b"\x89PNG\r\n\x1a\n"


def test_scan_from_bytes_roundtrip():
    assert scan_qr_from_bytes(_png_bytes(URI)) == URI


def test_scan_from_file_roundtrip(tmp_path):
    path = tmp_path / "code.png"
    generate_qr_file(URI, path)
    assert scan_qr_from_image(path) == URI


def test_scan_returns_plain_payload_when_no_otpauth_present():
    assert scan_qr_from_bytes(_png_bytes("hello-world")) == "hello-world"


def test_scan_from_bytes_invalid_image_returns_none():
    assert scan_qr_from_bytes(b"not-an-image") is None


def test_scan_from_missing_file_returns_none(tmp_path):
    assert scan_qr_from_image(tmp_path / "does-not-exist.png") is None


def test_mobile_decoder_prefers_otpauth_and_ignores_invalid_text(monkeypatch):
    payloads = [b"\xff", b"other QR", URI.encode()]
    decode = Mock(return_value=[SimpleNamespace(data=value) for value in payloads])
    decoder = SimpleNamespace(decode=decode, ZBarSymbol=SimpleNamespace(QRCODE=64))
    monkeypatch.setattr(sys, "platform", "android")
    monkeypatch.setitem(sys.modules, "zxingcpp", None)
    monkeypatch.setitem(sys.modules, "pyzbar", SimpleNamespace(pyzbar=decoder))
    assert scan_qr_from_bytes(_png_bytes(URI)) == URI
    assert decode.call_args.kwargs["symbols"] == [64]


def test_author_qr_codes_are_distinct_and_match_their_actions():
    """Check the actual bundled images without opening or logging any QR links."""
    from urllib.parse import urlsplit

    from src.config import Config
    from src.ui.components.author_card import PAYMENT_CODES, WECHAT_CONTACT

    def payload(asset):
        decoded = scan_qr_from_image(Config.get_assets_dir() / asset)
        assert decoded
        return urlsplit(decoded)

    contact = payload(WECHAT_CONTACT)
    wechat = payload(PAYMENT_CODES["wechat"][0])
    alipay = payload(PAYMENT_CODES["alipay"][0])
    assert (contact.scheme, contact.hostname) == ("https", "u.wechat.com")
    assert wechat.scheme == "wxp"
    assert (alipay.scheme, alipay.hostname) == ("https", "qr.alipay.com")
