#! python3.12
"""事故報告書 作成支援アプリを起動する（このファイルをダブルクリック）。

バッチファイル（.bat）はインターネットから入手するとスマートアプリコントロールに止められるため、
署名付きの Python で動くこのファイルから、仮想環境（.venv）の Python でアプリを開く。
"""

import ctypes
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
PYW = ROOT / ".venv" / "Scripts" / "pythonw.exe"

if not PYW.exists():
    ctypes.windll.user32.MessageBoxW(
        None, "セットアップがまだ終わっていません。\nsetup_app.py をダブルクリックしてセットアップしてください。",
        "事故報告書 作成支援", 0x10)
    sys.exit(1)

flags = getattr(subprocess, "DETACHED_PROCESS", 0) | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
subprocess.Popen([str(PYW), "-m", "accident_report.app"], cwd=str(ROOT), creationflags=flags,
                 env=dict(os.environ, PYTHONUTF8="1"))
