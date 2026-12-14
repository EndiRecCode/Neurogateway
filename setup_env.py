"""Generate independent tokens and an encryption key without overwriting secrets."""

import os
import secrets

if __name__ == "__main__":
    with open(os.open(".env", os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600), "w") as f:
        for name in ("NG_ADMIN", "NG_TOKEN", "NG_MASTER"):
            print(f"{name}={secrets.token_urlsafe(32)}", file=f)
