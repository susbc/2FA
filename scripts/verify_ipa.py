"""Validate an unsigned Flet device package without using Apple credentials."""

import hashlib
import io
import plistlib
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
APP = "Payload/Runner.app/"


def verify(ipa: Path) -> None:
    with zipfile.ZipFile(ipa) as package:
        if package.testzip() is not None:
            raise ValueError("Corrupt IPA")
        info = plistlib.loads(package.read(APP + "Info.plist"))
        if (
            info["DTPlatformName"] != "iphoneos"
            or "iPhoneOS" not in info["CFBundleSupportedPlatforms"]
        ):
            raise ValueError("A physical iPhone build is required")
        if info["CFBundleIdentifier"] != "com.rgj.two-fa-authenticator":
            raise ValueError("Unexpected bundle identifier")
        if not info.get("NSCameraUsageDescription") or not info.get(
            "NSPhotoLibraryUsageDescription"
        ):
            raise ValueError("Missing QR capture permissions")
        if APP + "embedded.mobileprovision" in package.namelist():
            raise ValueError("Unsigned packages must not include a provisioning profile")
        for path in (info["CFBundleExecutable"], "Frameworks/Flutter.framework/Flutter"):
            if not package.getinfo(APP + path).file_size:
                raise ValueError(f"Missing executable {path}")
        files = package.namelist()
        if not any("/python.bundle/stdlib/" in f for f in files):
            raise ValueError("Missing Python runtime")
        for module in ("flet", "pyotp", "sqlmodel", "cryptography", "pyzbar", "flet_qr_scanner"):
            if not any(f"/site-packages/{module}/" in f for f in files):
                raise ValueError(f"Missing Python package {module}")

        archive = APP + "Frameworks/App.framework/flutter_assets/app/app.zip"
        payload = package.read(archive)
        if hashlib.sha256(payload).hexdigest() != package.read(archive + ".hash").decode().strip():
            raise ValueError("Application archive hash mismatch")
        with zipfile.ZipFile(io.BytesIO(payload)) as bundle:
            for file in [
                ROOT / "main.py",
                *(ROOT / "src").rglob("*.py"),
                *(ROOT / "assets").rglob("*"),
            ]:
                if file.is_file() and file.suffix in {".py", ".jpg", ".png"}:
                    name = file.relative_to(ROOT).as_posix()
                    if bundle.read(name) != file.read_bytes():
                        raise ValueError(f"Incorrect application file {name}")
        print(
            "Verified iPhone package", info["CFBundleShortVersionString"], info["CFBundleVersion"]
        )


if __name__ == "__main__":
    verify(Path(sys.argv[1]))
