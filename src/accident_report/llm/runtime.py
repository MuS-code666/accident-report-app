"""Ollama（ローカルのAI実行環境）の場所の確認と起動。

Ollama は 127.0.0.1:11434 でだけ待ち受ける（端末の外からは使えない）。
アプリ起動時に Ollama が動いていなければ、ここから裏で起動する。
"""

from __future__ import annotations

import os
import shutil
import subprocess
import time
import urllib.request
from pathlib import Path

OLLAMA_URL = "http://127.0.0.1:11434"


def find_ollama() -> Path | None:
    exe = shutil.which("ollama")
    if exe:
        return Path(exe)
    default = Path(os.environ.get("LOCALAPPDATA", "")) / "Programs" / "Ollama" / "ollama.exe"
    return default if default.exists() else None


def is_running(timeout: float = 2) -> bool:
    try:
        with urllib.request.urlopen(f"{OLLAMA_URL}/api/version", timeout=timeout):
            return True
    except OSError:
        return False


def start_server(wait_seconds: float = 20) -> bool:
    """Ollama が止まっていれば、ウィンドウを出さずに起動する。起動できたら True。"""
    if is_running():
        return True
    exe = find_ollama()
    if exe is None:
        return False
    env = dict(os.environ)
    env["OLLAMA_HOST"] = "127.0.0.1:11434"  # 端末の外から接続できないようにする
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0) | getattr(subprocess, "DETACHED_PROCESS", 0)
    subprocess.Popen([str(exe), "serve"], env=env, creationflags=flags,
                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    end = time.monotonic() + wait_seconds
    while time.monotonic() < end:
        if is_running():
            return True
        time.sleep(0.5)
    return False
