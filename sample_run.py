"""Drives `cli.py --menu` with fixed inputs and records the real output in sample_run.txt.

It runs in a temporary copy of the project, so saved playlists are not touched.
"""
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import time

HERE = os.path.dirname(os.path.abspath(__file__))
LOG = os.path.join(HERE, "sample_run.txt")

# (what to type, seconds to wait for the screen afterwards)
STEPS = (
    ("p", 15), ("p", 4), ("p", 6), ("j", 12), ("k", 12), ("p", 4),
    ("9", 2),
    ("1", 2), ("Fearless Lost Sky", 12),
    ("1", 2), ("On and On Cartoon", 12),
    ("1", 2), ("Monody TheFatRat", 12),
    ("2", 2), ("zzz", 3),
    ("2", 2), ("Clair de Lune", 3),
    ("4", 3), ("9", 3), ("0", 2),
    ("9", 2), ("5", 3), ("9", 3), ("0", 2),
    ("9", 2), ("8", 3),
    ("0", 2), ("0", 3),
)


def main():
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as work:
        copy = os.path.join(work, "app")
        shutil.copytree(HERE, copy, ignore=shutil.ignore_patterns(
            "data", ".cache", ".git", ".venv", "venv", "screenshots", "__pycache__"))
        app = subprocess.Popen(
            [sys.executable, "-u", "cli.py", "--menu"], cwd=copy,
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
            env={**os.environ, "PYTHONIOENCODING": "utf-8"})
        with open(LOG, "wb") as log:
            log.write(b"$ python cli.py --menu\n")

            def record():
                for chunk in iter(lambda: app.stdout.read1(4096), b""):
                    log.write(chunk.replace(b"\r\n", b"\n"))

            reader = threading.Thread(target=record)
            reader.start()
            time.sleep(5)
            for text, wait in STEPS:
                if app.poll() is not None:
                    break
                print("typing:", text)
                log.write(f"{text}\n".encode())
                app.stdin.write(f"{text}\n".encode())
                app.stdin.flush()
                time.sleep(wait)
            app.stdin.close()
            try:
                app.wait(timeout=20)
            except subprocess.TimeoutExpired:
                app.kill()
            reader.join()
    print("Saved", LOG)


if __name__ == "__main__":
    main()
