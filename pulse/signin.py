import base64
from dataclasses import dataclass, field
import json
import os
import shutil
import socket
import struct
import subprocess
import threading
import time

from pulse import vault
from pulse.config import CACHE_DIR

PROFILE = os.path.join(CACHE_DIR, "signin")
LOGIN_URL = "https://accounts.google.com/ServiceLogin?service=youtube&continue=https%3A%2F%2Fwww.youtube.com%2F"
BROWSERS = (
    (r"Google\Chrome\Application\chrome.exe", "google-chrome", "Google Chrome"),
    (r"Microsoft\Edge\Application\msedge.exe", "microsoft-edge", "Microsoft Edge"),
    (r"BraveSoftware\Brave-Browser\Application\brave.exe", "brave-browser", "Brave Browser"),
    (r"Chromium\Application\chrome.exe", "chromium", "Chromium"),
    (r"Vivaldi\Application\vivaldi.exe", "vivaldi", "Vivaldi"),
)


def find_browser() -> str:
    for windows_path, command, app in BROWSERS:
        for variable in ("PROGRAMFILES", "PROGRAMFILES(X86)", "LOCALAPPDATA"):
            root = os.environ.get(variable)
            if root and os.path.isfile(os.path.join(root, windows_path)):
                return os.path.join(root, windows_path)
        mac = f"/Applications/{app}.app/Contents/MacOS/{app}"
        found = mac if os.path.isfile(mac) else shutil.which(command) or shutil.which(command + "-browser")
        if found:
            return found
    return ""


def _ask_browser(port: int, path: str, method: str) -> dict:
    with socket.create_connection(("127.0.0.1", port), timeout=15) as sock:
        key = base64.b64encode(os.urandom(16)).decode()
        sock.sendall((f"GET {path} HTTP/1.1\r\nHost: 127.0.0.1:{port}\r\nUpgrade: websocket\r\nConnection: Upgrade\r\n"
                      f"Sec-WebSocket-Key: {key}\r\nSec-WebSocket-Version: 13\r\n\r\n").encode())
        with sock.makefile("rb") as stream:
            if b"101" not in stream.readline():
                raise OSError("The browser refused the connection")
            while stream.readline() not in (b"\r\n", b""):
                pass
            body, mask = json.dumps({"id": 1, "method": method}).encode(), os.urandom(4)
            sock.sendall(bytes([0x81, 0x80 | len(body)]) + mask + bytes(b ^ mask[i % 4] for i, b in enumerate(body)))
            message = b""
            while True:
                head = stream.read(2)
                if len(head) < 2 or head[0] & 15 == 8:
                    raise OSError("The browser closed the connection")
                length = head[1] & 127
                if length > 125:
                    length = struct.unpack(">H" if length == 126 else ">Q", stream.read(2 if length == 126 else 8))[0]
                if length > (16 << 20):
                    raise OSError("Browser reply exceeded max frame size")
                data = stream.read(length)
                if head[0] & 15 > 2:
                    continue
                message += data
                if head[0] & 0x80:
                    reply = json.loads(message)
                    if reply.get("id") == 1:
                        if "error" in reply:
                            raise OSError(f"Browser error: {reply['error']}")
                        return reply["result"]
                    message = b""


def _read_cookies(browser: str) -> list[dict]:
    port_file = os.path.join(PROFILE, "DevToolsActivePort")
    if os.path.exists(port_file):
        os.remove(port_file)
    proc = subprocess.Popen([browser, f"--user-data-dir={PROFILE}", "--headless=new", "--remote-debugging-port=0",
                             "--no-first-run", "--disable-gpu", "about:blank"])
    _state.open_procs[:] = [p for p in _state.open_procs if p.poll() is None]
    _state.open_procs.append(proc)
    try:
        for _ in range(200):
            try:
                with open(port_file, encoding="utf-8") as f:
                    port, path = f.read().split()
                break
            except (OSError, ValueError):
                time.sleep(0.1)
        else:
            raise OSError("The browser did not start")
        return _ask_browser(int(port), path, "Storage.getCookies")["cookies"]
    finally:
        proc.terminate()
        try:
            proc.wait(10)
        except subprocess.TimeoutExpired:
            proc.kill()


@dataclass
class _SigninState:
    open_procs: list = field(default_factory=list)


_state = _SigninState()
_closing = threading.Event()


def cancel():
    _closing.set()
    running = [p for p in _state.open_procs if p.poll() is None]
    for proc in running:
        proc.terminate()
        try:
            proc.wait(3)
        except subprocess.TimeoutExpired:
            proc.kill()
    if running:
        shutil.rmtree(PROFILE, ignore_errors=True)


def sign_in():
    browser = find_browser()
    if not browser:
        raise OSError("Needs Chrome, Edge, Brave, Chromium or Vivaldi")
    shutil.rmtree(PROFILE, ignore_errors=True)
    os.makedirs(PROFILE, exist_ok=True)
    try:
        window = subprocess.Popen([browser, f"--user-data-dir={PROFILE}", "--no-first-run", "--no-default-browser-check",
                                   "--disable-background-mode", "--new-window", LOGIN_URL])
        _state.open_procs[:] = [p for p in _state.open_procs if p.poll() is None]
        _state.open_procs.append(window)
        try:
            window.wait(600)
        except subprocess.TimeoutExpired:
            window.kill()
            raise OSError("Sign-in timed out") from None
        if _closing.wait(1):
            raise OSError("Sign-in cancelled")
        cookies = [c for c in _read_cookies(browser) if c["domain"].lstrip(".").split(".")[-2:] == ["youtube", "com"]]
        if not any(c["domain"].endswith("youtube.com") and c["name"] in ("LOGIN_INFO", "SID", "__Secure-3PSID")
                   for c in cookies):
            raise OSError("Not signed in. Finish signing in before closing the window")
        lines = ["# Netscape HTTP Cookie File"]
        for c in cookies:
            domain = ("#HttpOnly_" if c.get("httpOnly") else "") + c["domain"]
            lines.append("\t".join((domain, "TRUE" if c["domain"].startswith(".") else "FALSE", c["path"],
                                    "TRUE" if c["secure"] else "FALSE", str(max(0, int(c.get("expires", 0)))),
                                    c["name"], c["value"])))
        vault.save("\n".join(lines) + "\n")
    finally:
        shutil.rmtree(PROFILE, ignore_errors=True)


def sign_out():
    vault.clear()


def signed_in() -> bool:
    return vault.exists()
