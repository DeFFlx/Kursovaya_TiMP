"""Create local secrets exactly once. Never print these values."""
from pathlib import Path
import base64
import secrets

if __name__ == "__main__":
    path = Path(__file__).with_name(".env")
    if not path.exists():
        with path.open("x", encoding="ascii") as f:
            print("DB_PASSWORD=" + secrets.token_hex(24), file=f)
            print("SECRET_KEY=" + secrets.token_hex(32), file=f)
            print("FERNET_KEY=" + base64.urlsafe_b64encode(secrets.token_bytes(32)).decode(), file=f)
            print("DEMO_PASSWORD=" + secrets.token_urlsafe(16), file=f)
            print("LOCAL_HTTP=0", file=f)
