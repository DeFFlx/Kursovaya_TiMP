"""Container entry point. Never run on the Windows host."""
import json
import os
import sys
from pathlib import Path

if __name__ == "__main__":
    if not Path("/.dockerenv").exists() or os.getuid() != 65534:
        raise SystemExit(125)
    payload = json.load(sys.stdin)
    Path("/tmp/main.py").write_text(payload["code"], encoding="utf-8")
    Path("/tmp/data").write_text(payload["stdin"], encoding="utf-8")
    with open("/tmp/data", "rb") as stream:
        os.dup2(stream.fileno(), 0)
    os.execv(sys.executable, [sys.executable, "-I", "-B", "/tmp/main.py"])
