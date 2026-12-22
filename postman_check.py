"""Run the collection through Newman. Keep credentials and response bodies out of reports."""
import json
import sys
import os
from pathlib import Path
from dotenv import dotenv_values
from nodejs_wheel import node, npm

ROOT = Path(__file__).resolve().parent
os.chdir(ROOT)
tools = ROOT / ".run" / "newman"
tools.mkdir(parents=True, exist_ok=True)
if not (tools / "node_modules" / "newman" / "package.json").is_file():
    if "--offline" in sys.argv:
        sys.exit("Newman unavailable offline. Run sh prepare.sh --extras while online.")
    result = npm(["install", "--prefix", str(tools), "--cache", str(tools / "cache"),
                  "--no-audit", "--no-fund", "--ignore-scripts", "--fetch-retries=1",
                  "newman@6.2.1"])
    if result:
        sys.exit(result)

if "--prepare-only" in sys.argv:
    sys.exit(node(["-e", "require('./.run/newman/node_modules/newman')"]))

os.environ["LAB52_DEMO"] = dotenv_values(".env")["DEMO_PASSWORD"]
sys.exit(node(["postman_check.cjs"]))
