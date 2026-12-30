"""Starts the dashboard from a throwaway copy of the project, so browser tests never write into the
repository's outputs/ folder. Requires Playwright and a local Chrome or Chromium; otherwise the caller
skips with the exact reason."""
from __future__ import annotations

import os
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
CHROME_CANDIDATES = ["/usr/bin/google-chrome", "/usr/bin/chromium", "/usr/bin/chromium-browser"]


def chrome_path() -> str | None:
    for c in CHROME_CANDIDATES:
        if Path(c).exists():
            return c
    return None


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def copy_project(dest: Path) -> Path:
    def ignore(dirpath, names):
        skip = {"outputs", "venv", ".venv", "__pycache__", ".pytest_cache", "results", ".git"}
        return [n for n in names if n in skip]
    shutil.copytree(ROOT, dest, ignore=ignore)
    (dest / "outputs").mkdir(exist_ok=True)
    return dest


class Dashboard:
    def __init__(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="dg_browser_"))
        self.project = copy_project(self.tmp / "project")
        self.port = free_port()
        self.url = f"http://127.0.0.1:{self.port}"
        self.proc = None

    def __enter__(self):
        # A throwaway HOME with an empty-email credentials file: Streamlit otherwise asks an
        # onboarding question on first run and exits when stdin is closed. The user's own config is untouched.
        home = self.tmp / "home"
        (home / ".streamlit").mkdir(parents=True, exist_ok=True)
        (home / ".streamlit" / "credentials.toml").write_text('[general]\nemail = ""\n', encoding="utf-8")
        env = {**os.environ, "HOME": str(home)}
        self.proc = subprocess.Popen(
            [sys.executable, "-m", "streamlit", "run", str(self.project / "dashboard" / "streamlit_app.py"),
             "--server.port", str(self.port)],
            cwd=self.project, env=env, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT, text=True)
        deadline = time.time() + 90
        while time.time() < deadline:
            try:
                with urllib.request.urlopen(self.url + "/_stcore/health", timeout=2) as r:
                    if r.read().decode().strip() == "ok":
                        return self
            except Exception:
                time.sleep(0.5)
        self.__exit__(None, None, None)
        raise RuntimeError("dashboard did not start within 90 seconds")

    def __exit__(self, *exc):
        if self.proc and self.proc.poll() is None:
            self.proc.terminate()
            try:
                self.proc.wait(timeout=10)
            except subprocess.TimeoutExpired:
                self.proc.kill()
        return False

    @property
    def runs_dir(self) -> Path:
        return self.project / "outputs" / "runs"
