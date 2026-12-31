"""Prepare a new version: python publish.py, then commit and push.

Runs the tests, then writes app/update.json with the version number from
app/voice.py and the checksum of every file that PCs should receive.
"""
import hashlib
import json
import pathlib
import re
import subprocess
import sys

ROOT = pathlib.Path(__file__).resolve().parent
APP = ROOT / "app"
FILES = ["voice.py", "models/speech.npz", "tinyasr/tinyasr.dll", "models/wh.dll"]

subprocess.run([sys.executable, str(ROOT / "tests" / "test_commands.py")], check=True)
version = int(re.search(r"^VERSION = (\d+)$", (APP / "voice.py").read_text("utf-8"), re.M)[1])
files = {n: {"sha256": hashlib.sha256((APP / n).read_bytes()).hexdigest()} for n in FILES}
target = APP / "update.json"
old = json.loads(target.read_text()) if target.exists() else {"version": 0, "files": {}}
if files != old["files"] and version <= old["version"]:
    sys.exit(f"Files changed: raise VERSION in app/voice.py above {old['version']}")
target.write_text(json.dumps({"version": version, "files": files}, indent=2) + "\n", newline="\n")
print("Ready to commit: version", version)
