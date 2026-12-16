"""Check Web/SQLite backup exchange with synthetic data in a temporary directory."""

import json
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

    from src.core.crypto import KeyDerivationParams, create_fernet, derive_key
    from src.core.otp import Algorithm, OTPAccount, OTPType
    from src.core.vault import Vault
    from src.utils.export_import import export_json

    password = "备份密码🔑"
    sample = [
        OTPAccount(
            "internal-1", "GitHub", "example", "JBSWY3DPEHPK3PXP",
            is_github=True, github_token="excluded", notes="测试 🔒",
        ),
        OTPAccount(
            "internal-2", "Example", "example@invalid", "GEZDGNBVGY3TQOJQ",
            otp_type=OTPType.HOTP, algorithm=Algorithm.SHA256, digits=8, counter=23,
            group="工作", icon="sample",
        ),
    ]
    with TemporaryDirectory() as tmp:
        vault = Vault(Path(tmp) / "synthetic.db")
        vault.create("local-test-password")
        if sys.argv[1] == "export":
            assert vault.import_accounts(sample) == 2
            sys.stdout.buffer.write(vault.export_encrypted_backup(password))
        else:
            blob = sys.stdin.buffer.read()
            size = int.from_bytes(blob[:4], "big")
            params = KeyDerivationParams.from_dict(json.loads(blob[4:4 + size]))
            fernet = create_fernet(derive_key(password, params))
            # Verify no internal IDs or OAuth credentials crossed the format boundary.
            data = json.loads(fernet.decrypt(blob[4 + size:]))
            assert data == json.loads(export_json(sample))
            assert vault.import_encrypted_backup(blob, password) == 2
            assert json.loads(export_json(vault.get_all_accounts())) == data
