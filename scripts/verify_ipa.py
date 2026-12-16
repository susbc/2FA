"""Validate an unsigned Flet device package without using Apple credentials."""

import hashlib
import io
import plistlib
import struct
import sys
import zipfile
from pathlib import Path

if sys.version_info >= (3, 11):
    import tomllib
else:
    import tomli as tomllib

ROOT = Path(__file__).resolve().parents[1]
APP = "Payload/Runner.app/"
RUNTIME = APP + "Frameworks/serious_python_darwin.framework/python.bundle/"


def check_executable(package: zipfile.ZipFile, path: str) -> None:
    # Flutter uses lipo to combine App.framework even for a single device slice.
    with package.open(APP + path) as binary:
        header = binary.read(32)
        if header[:4] == bytes.fromhex("cafebabe"):
            count = int.from_bytes(header[4:8], "big")
            binary.seek(8)
            header = b""
            for _ in range(min(count, 32)):
                entry = binary.read(20)
                if len(entry) < 20:
                    break
                cpu, _, offset, size, _ = struct.unpack(">5I", entry)
                if (
                    cpu == 0x0100000C
                    and size >= 32
                    and offset + size <= package.getinfo(APP + path).file_size
                ):
                    binary.seek(offset)
                    header = binary.read(32)
                    break
        if len(header) != 32 or header[:8] != bytes.fromhex("cffaedfe 0c000001"):
            raise ValueError(f"Expected an arm64 Mach-O binary at {path}")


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
        config = tomllib.loads((ROOT / "pyproject.toml").read_text("utf-8"))
        if (
            info["CFBundleShortVersionString"] != config["project"]["version"]
            or info["CFBundleVersion"] != str(config["tool"]["flet"]["build_number"])
            or info["MinimumOSVersion"] != "15.5"
        ):
            raise ValueError("Unexpected app version, build number or iOS deployment target")
        if not info.get("NSCameraUsageDescription") or not info.get(
            "NSPhotoLibraryUsageDescription"
        ):
            raise ValueError("Missing QR capture permissions")
        if APP + "embedded.mobileprovision" in package.namelist():
            raise ValueError("Unsigned packages must not include a provisioning profile")
        check_executable(package, info["CFBundleExecutable"])
        for framework in ("App", "Flutter", "serious_python_darwin"):
            check_executable(package, f"Frameworks/{framework}.framework/{framework}")
        files = [entry.filename for entry in package.infolist() if entry.file_size]
        if not any(f.startswith(RUNTIME + "stdlib/") for f in files):
            raise ValueError("Missing Python runtime")
        for module in ("flet", "pyotp", "sqlmodel", "cryptography", "pyzbar", "flet_qr_scanner"):
            if not any(f.startswith(RUNTIME + f"site-packages/{module}/") for f in files):
                raise ValueError(f"Missing Python package {module}")
        links = [
            f for f in files if f.startswith(RUNTIME + "site-packages/") and f.endswith(".fwork")
        ]
        if not links:
            raise ValueError("Missing Python native modules")
        for link in links:
            check_executable(package, package.read(link).decode().strip())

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
