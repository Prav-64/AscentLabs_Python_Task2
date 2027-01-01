import os
import shutil
import subprocess
import sys
import time

RESTART_CODE = 75
CHILD_FLAG = "PULSE_CHILD"


def app_command():
    if getattr(sys, "frozen", False):
        return [sys.executable] + sys.argv[1:]
    return [sys.executable, os.path.abspath(__file__)] + sys.argv[1:]


def wipe():
    from pulse.config import CACHE_DIR, DATA_DIR, PREFS_PATH
    from pulse.util import read_json

    chosen = read_json(PREFS_PATH, {}).get("cache_dir")
    if chosen:
        shutil.rmtree(os.path.join(chosen, "PulseCache"), ignore_errors=True)
    for folder in (CACHE_DIR, DATA_DIR):
        shutil.rmtree(folder, ignore_errors=True)


def keep_running():
    environment = dict(os.environ)
    environment[CHILD_FLAG] = "1"
    code = RESTART_CODE
    while code == RESTART_CODE:
        code = subprocess.call(app_command(), env=environment)
        if code == RESTART_CODE + 1:
            wipe()
            code = RESTART_CODE
    return code


if __name__ == "__main__":
    if os.environ.get(CHILD_FLAG):
        started = time.perf_counter()
        from pulse import app

        print(f"[Start] libraries {time.perf_counter() - started:.1f}s", flush=True)
        app.run(RESTART_CODE)
    else:
        sys.exit(keep_running())
