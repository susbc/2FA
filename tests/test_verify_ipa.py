"""Exercise the release checks with minimal fixture data, without an Apple SDK."""

import hashlib
import io
import plistlib
import struct
import zipfile

import pytest

from scripts import verify_ipa
from scripts.verify_ipa import APP, RUNTIME

ARCHIVE = APP + "Frameworks/App.framework/flutter_assets/app/app.zip"
NATIVE = "Frameworks/example.framework/example"


@pytest.fixture
def package(tmp_path, monkeypatch):
    monkeypatch.setattr(verify_ipa, "ROOT", tmp_path)
    (tmp_path / "pyproject.toml").write_text(
        '[project]\nversion="1.2.3"\n[tool.flet]\nbuild_number=7'
    )
    (tmp_path / "main.py").write_text("pass")
    data = io.BytesIO()
    with zipfile.ZipFile(data, "w") as bundle:
        bundle.write(tmp_path / "main.py", "main.py")
    header = bytes.fromhex("cffaedfe 0c000001") + bytes(24)
    files = {
        APP + "Runner": header,
        RUNTIME + "stdlib/os.py": b"pass",
        RUNTIME + "site-packages/example.fwork": NATIVE.encode(),
        APP + NATIVE: header,
        ARCHIVE: data.getvalue(),
        ARCHIVE + ".hash": hashlib.sha256(data.getvalue()).hexdigest().encode(),
    }
    for framework in ("App", "Flutter", "serious_python_darwin"):
        files[APP + f"Frameworks/{framework}.framework/{framework}"] = header
    for module in ("flet", "pyotp", "sqlmodel", "cryptography", "pyzbar", "flet_qr_scanner"):
        files[RUNTIME + f"site-packages/{module}/__init__.py"] = b"pass"

    def validate(**overrides):
        info = {
            "DTPlatformName": "iphoneos",
            "CFBundleSupportedPlatforms": ["iPhoneOS"],
            "CFBundleIdentifier": "com.rgj.two-fa-authenticator",
            "CFBundleShortVersionString": "1.2.3",
            "CFBundleVersion": "7",
            "MinimumOSVersion": "15.5",
            "NSCameraUsageDescription": "Scan",
            "NSPhotoLibraryUsageDescription": "Select",
            "CFBundleExecutable": "Runner",
            **overrides,
        }
        path = tmp_path / "fixture.zip"
        with zipfile.ZipFile(path, "w") as archive:
            archive.writestr(APP + "Info.plist", plistlib.dumps(info))
            for name, content in files.items():
                archive.writestr(name, content)
        verify_ipa.verify(path)

    return files, validate


def test_valid_structure(package):
    _, validate = package
    validate()


def test_flutter_lipo_container_requires_a_real_arm64_slice(package):
    files, validate = package
    path = APP + "Frameworks/App.framework/App"
    arm = files[path]
    index = struct.pack(">7I", 0xCAFEBABE, 1, 0x0100000C, 0, 32, len(arm), 5)
    files[path] = index.ljust(32, b"\0") + arm
    validate()
    files[path] = index.ljust(32, b"\0") + bytes(len(arm))
    with pytest.raises(ValueError, match="arm64"):
        validate()


@pytest.mark.parametrize(
    ("field", "value", "message"),
    [
        ("DTPlatformName", "iphonesimulator", "physical iPhone"),
        ("CFBundleShortVersionString", "0.1.0", "version"),
        ("CFBundleVersion", "6", "build number"),
        ("MinimumOSVersion", "13.0", "deployment target"),
        ("NSCameraUsageDescription", "", "permissions"),
        ("NSPhotoLibraryUsageDescription", "", "permissions"),
    ],
)
def test_rejects_invalid_device_metadata(package, field, value, message):
    _, validate = package
    with pytest.raises(ValueError, match=message):
        validate(**{field: value})


@pytest.mark.parametrize(
    ("name", "value", "message"),
    [
        (APP + "embedded.mobileprovision", b"data", "provisioning profile"),
        (APP + "Runner", bytes(32), "arm64"),
        (APP + NATIVE, b"broken", "arm64"),
        (RUNTIME + "site-packages/pyotp/__init__.py", b"", "pyotp"),
        (RUNTIME + "site-packages/example.fwork", b"", "native modules"),
        (ARCHIVE + ".hash", b"bad", "hash mismatch"),
    ],
)
def test_rejects_incomplete_or_wrong_contents(package, name, value, message):
    files, validate = package
    files[name] = value
    with pytest.raises(ValueError, match=message):
        validate()


def test_rejects_stale_sources_even_when_hash_matches(package, tmp_path):
    _, validate = package
    (tmp_path / "main.py").write_text("print('changed')")
    with pytest.raises(ValueError, match=r"main\.py"):
        validate()
