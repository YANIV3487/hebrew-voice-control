# -*- coding: utf-8 -*-
"""Starts voice.py and installs updates it has downloaded.

A new version must report that it is ready within two minutes.  If it does not,
the previous version is put back, and that update is never tried again.
Kept separate and small on purpose: updates never replace this file.
"""
import hashlib
import json
import os
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
UPDATE = os.path.join(HERE, "update")
STAGED = os.path.join(UPDATE, "staged")
BACKUP = os.path.join(UPDATE, "backup")
PLAN = os.path.join(UPDATE, "staged.json")
UNDO = os.path.join(UPDATE, "undo.json")        # exists while an update is on trial
READY = os.path.join(UPDATE, "ready")
BAD = os.path.join(UPDATE, "bad.json")
RESTART = 75                                    # exit code: "start me again"
TRIAL_SECONDS = 120
# Ended on purpose: normally, Task Manager, Stop-Process, or its window was closed
CLOSED = (0, 1, -1, 0xFFFFFFFF, 0xC000013A, 0xC000013A - 2 ** 32)


def read(path, default):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return default


def write(path, value):
    with open(path + ".tmp", "w", encoding="utf-8") as f:
        json.dump(value, f)
    os.replace(path + ".tmp", path)


def remove(path):
    if os.path.exists(path):
        os.remove(path)


def copy(source, target):
    """All or nothing, even if the power goes out."""
    with open(source, "rb") as f:
        data = f.read()
    with open(target + ".tmp", "wb") as f:
        f.write(data)
        f.flush()
        os.fsync(f.fileno())
    os.replace(target + ".tmp", target)


def undo():
    """Put the previous version back."""
    plan = read(UNDO, None)
    if plan is None:
        return
    for name in plan["old"]:
        copy(os.path.join(BACKUP, name), os.path.join(HERE, name))
    write(BAD, sorted(set(read(BAD, []) + [plan["version"]])))
    remove(UNDO)
    print("Update", plan["version"], "did not work; the previous version is back")


def install():
    """Install a downloaded update.  True if there was one."""
    plan = read(PLAN, None)
    if plan is None:
        return False
    remove(PLAN)
    names = list(plan["files"])
    for name in names:
        with open(os.path.join(STAGED, name), "rb") as f:
            if hashlib.sha256(f.read()).hexdigest() != plan["files"][name]["sha256"]:
                print("The downloaded update is damaged; ignoring it")
                return False
    old = [n for n in names if os.path.exists(os.path.join(HERE, n))]
    for name in old:
        os.makedirs(os.path.dirname(os.path.join(BACKUP, name)), exist_ok=True)
        copy(os.path.join(HERE, name), os.path.join(BACKUP, name))
    write(UNDO, {"version": plan["version"], "old": old})
    for name in names:
        os.makedirs(os.path.dirname(os.path.join(HERE, name)), exist_ok=True)
        copy(os.path.join(STAGED, name), os.path.join(HERE, name))
    print("Installed update", plan["version"])
    return True


def main():
    os.makedirs(UPDATE, exist_ok=True)
    undo()                      # the PC was switched off in the middle of a trial
    crashes = []
    while True:
        try:
            trial = install()
        except Exception as e:
            print("Update failed:", e)
            undo()
            trial = False
        remove(READY)
        app = subprocess.Popen([sys.executable, "-E", "-s", os.path.join(HERE, "voice.py")], cwd=HERE)
        end = time.monotonic() + TRIAL_SECONDS
        while app.poll() is None:
            time.sleep(0.3)
            if trial:
                if os.path.exists(READY):
                    remove(UNDO)
                    trial = False
                elif time.monotonic() > end:
                    app.kill()
                    app.wait()
        if trial:
            undo()
            continue
        if app.returncode == RESTART:
            continue
        if app.returncode in CLOSED:
            return app.returncode
        # A crash.  He may not be able to start it again himself, so do it for him
        crashes = [t for t in crashes if time.monotonic() - t < 300] + [time.monotonic()]
        print("The app crashed, code", hex(app.returncode & 0xFFFFFFFF))
        if len(crashes) > 3:
            return 1


if __name__ == "__main__":
    sys.exit(main())
