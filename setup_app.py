#! python3.12
"""事故報告書 作成支援アプリ（パイロット版）のセットアップ。

使い方: このファイル（setup_app.py）をダブルクリックする。
    または、このフォルダーで PowerShell を開いて  py -3.12 setup_app.py
（バッチファイルはスマートアプリコントロールに止められるため使わない）

インターネットに接続した状態で実行する。終われば、以降はネットワークなしで動く。
何度実行しても大丈夫（済んでいる手順は飛ばす）。途中で止まったら、もう一度実行する。

オプション:
    --yes             確認の質問にすべて「はい」で答える
    --skip-models     AIモデル・音声認識モデルのダウンロードを飛ばす（動作確認用）
    --with-medium     予備の音声認識モデル（medium）も入れる（処理が遅い端末向け）
    --no-shortcut     デスクトップのショートカットを作らない

この中で使うのは Python の標準機能だけ（まだ何も入っていない端末で動かすため）。
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import time
import urllib.request
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent
VENV = ROOT / ".venv"
VENV_PY = VENV / "Scripts" / "python.exe"
VENV_PYW = VENV / "Scripts" / "pythonw.exe"
LOG = ROOT / "setup_log.txt"
OLLAMA_URL = "http://127.0.0.1:11434"
OLLAMA_MODELS = ["qwen3:4b", "qwen3:8b"]
ASR_MODEL = "large-v3-turbo"
NEED_GB = 15
APP_NAME = "事故報告書 作成支援"
PAUSE_AT_END = False  # main() で決める（ダブルクリックで起動したとき True）


# ---- 表示とログ ----------------------------------------------------------

def log(msg: str) -> None:
    with LOG.open("a", encoding="utf-8") as f:
        f.write(f"[{datetime.now():%Y-%m-%d %H:%M:%S}] {msg}\n")


def say(msg: str = "") -> None:
    print(msg, flush=True)
    log(msg)


def step(n: int, total: int, title: str) -> None:
    say(f"\n==== [{n}/{total}] {title} ====")


def pause_if_double_clicked() -> None:
    """ダブルクリックで開いた黒い画面が、結果を読む前に閉じないようにする。"""
    if PAUSE_AT_END:
        try:
            input("\nEnter キーを押すと閉じます。")
        except EOFError:
            pass


def fail(msg: str) -> None:
    say(f"\n×  {msg}")
    say(f"   詳しい記録: {LOG}")
    pause_if_double_clicked()
    sys.exit(1)


def ask(question: str, yes: bool) -> bool:
    if yes:
        say(f"{question} → はい（--yes）")
        return True
    ans = input(f"{question} [Y/n]: ").strip().lower()
    log(f"{question} → {ans or 'y'}")
    return ans in ("", "y", "yes", "はい")


def utf8_env(env: dict | None = None) -> dict:
    """子プロセスの Python が UTF-8 で出力するようにする（日本語版 Windows の標準は cp932 のため）。"""
    e = dict(env if env is not None else os.environ)
    e["PYTHONUTF8"] = "1"
    e["PYTHONIOENCODING"] = "utf-8"
    return e


def run(cmd: list[str], env: dict | None = None, check: bool = True) -> subprocess.CompletedProcess:
    log("実行: " + " ".join(cmd))
    p = subprocess.run(cmd, env=utf8_env(env), text=True, encoding="utf-8", errors="replace",
                       stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    log(p.stdout[-4000:] if p.stdout else "")
    if check and p.returncode != 0:
        tail = "\n".join((p.stdout or "").strip().splitlines()[-15:])
        fail(f"コマンドが失敗しました: {' '.join(cmd)}\n{tail}")
    return p


def run_live(cmd: list[str], env: dict | None = None) -> int:
    """進み具合（ダウンロードの%など）をそのまま画面に出して実行する。"""
    log("実行: " + " ".join(cmd))
    return subprocess.call(cmd, env=utf8_env(env))


def _dir_size(path: Path) -> int:
    total = 0
    for p in path.rglob("*") if path.exists() else []:
        try:
            if p.is_file():
                total += p.stat().st_size
        except OSError:
            pass
    return total


STALL_SECONDS = 180  # この間ダウンロードが1バイトも進まなければ、止めてやり直す
DOWNLOAD_ATTEMPTS = 5


def download_with_watchdog(cmd: list[str], watch: Path, env: dict | None = None) -> bool:
    """ダウンロードを実行し、途中で止まったら（通信が切れたまま待ち続ける場合など）やり直す。

    どちらのダウンロードも、やり直すと途中から続きを取得する。
    """
    for attempt in range(1, DOWNLOAD_ATTEMPTS + 1):
        log(f"実行（{attempt}回目）: " + " ".join(cmd))
        proc = subprocess.Popen(cmd, env=utf8_env(env))
        last_size, last_change = _dir_size(watch), time.monotonic()
        while proc.poll() is None:
            time.sleep(10)
            size = _dir_size(watch)
            if size != last_size:
                last_size, last_change = size, time.monotonic()
            elif time.monotonic() - last_change > STALL_SECONDS:
                say(f"\n△ ダウンロードが {STALL_SECONDS // 60} 分間進まないため、やり直します"
                    f"（{attempt}/{DOWNLOAD_ATTEMPTS}回目。続きから取得します）…")
                proc.kill()
                proc.wait()
                break
        if proc.returncode == 0:
            return True
        if attempt < DOWNLOAD_ATTEMPTS:
            time.sleep(5)
    return False


# ---- 各手順 --------------------------------------------------------------

MAX_ROOT_LEN = 75  # 260 −「\.venv」− 部品の中の最も長いパス（約170文字）− 余裕


def long_paths_enabled() -> bool:
    try:
        import winreg

        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"SYSTEM\CurrentControlSet\Control\FileSystem") as k:
            return winreg.QueryValueEx(k, "LongPathsEnabled")[0] == 1
    except OSError:
        return False


def check_environment() -> None:
    if os.name != "nt":
        fail("このアプリは Windows 専用です。")
    if sys.version_info[:2] != (3, 12):
        fail(f"Python 3.12 で実行してください（いまは {sys.version.split()[0]}）。\n"
             "   コマンド: py -3.12 setup_app.py\n"
             "   Python 3.12 がなければ https://www.python.org/downloads/windows/ から入れてください。")
    free = shutil.disk_usage(ROOT).free / 1024**3
    say(f"Python {sys.version.split()[0]} / 空き容量 {free:.0f} GB / フォルダー {ROOT}")
    if free < NEED_GB:
        fail(f"ディスクの空きが足りません（{NEED_GB} GB 以上必要。AIモデルが大きいため）。")
    # Windows はパスが260文字を超えるとファイルを作れない（部品の中に 170 文字近いパスがある）
    if not long_paths_enabled() and len(str(ROOT)) > MAX_ROOT_LEN:
        fail(f"フォルダーの場所が深すぎます（{len(str(ROOT))} 文字。{MAX_ROOT_LEN} 文字以内にしてください）。\n"
             "   フォルダーを短い場所に移してから、もう一度実行してください。例: C:\\事故報告アプリ")
    for name in ("src", "config", "templates", "requirements-lock.txt", "start_app.pyw"):
        if not (ROOT / name).exists():
            fail(f"配布フォルダーの中身が足りません: {name}　フォルダーを丸ごとコピーし直してください。")


def setup_venv() -> None:
    if VENV_PY.exists():
        say("仮想環境はあります（.venv）。")
    else:
        say("仮想環境（.venv）を作っています…")
        run([sys.executable, "-m", "venv", str(VENV)])
    say("必要な部品を入れています（数分かかります）…")
    run([str(VENV_PY), "-m", "pip", "install", "--disable-pip-version-check", "-q",
         "-r", str(ROOT / "requirements-lock.txt")])
    # アプリ本体（src）を仮想環境から読めるようにする（ビルド不要）
    # Windows の仮想環境では場所が決まっている。子プロセスの出力からは読まない
    # （日本語のフォルダー名が文字化けして、存在しない場所に書こうとしたことがあった）
    site = VENV / "Lib" / "site-packages"
    if not site.is_dir():
        fail(f"仮想環境の部品の場所が見つかりません: {site}　.venv フォルダーを削除して、もう一度実行してください。")
    (site / "accident_report.pth").write_text(str(ROOT / "src") + "\n", encoding="utf-8")
    say("部品を入れました。")


def check_imports() -> None:
    """スマートアプリコントロール（SAC）で読み込みを止められる部品がないか確かめる。"""
    mods = ["numpy", "ctranslate2", "onnxruntime", "PySide6.QtWidgets", "PySide6.QtSvg",
            "PySide6.QtTextToSpeech", "sounddevice", "PIL.Image", "openpyxl", "pydantic", "yaml"]
    bad = []
    for m in mods:
        p = run([str(VENV_PY), "-c", f"import {m}"], check=False)
        if p.returncode != 0:
            bad.append((m, (p.stdout or "").strip().splitlines()[-1:] or [""]))
    p = run([str(VENV_PY), "-c", "from accident_report.speech.asr import _import_faster_whisper; _import_faster_whisper()"],
            check=False)
    if p.returncode != 0:
        bad.append(("faster_whisper", (p.stdout or "").strip().splitlines()[-1:]))
    if bad:
        detail = "\n".join(f"   - {m}: {e[0] if e else ''}" for m, e in bad)
        fail("読み込めない部品があります。Windows の「スマートアプリコントロール」に止められている可能性があります。\n"
             f"{detail}\n   この画面の内容を開発元に知らせてください。")
    say("すべての部品を読み込めました。")


def find_ollama() -> Path | None:
    exe = shutil.which("ollama")
    if exe:
        return Path(exe)
    default = Path(os.environ.get("LOCALAPPDATA", "")) / "Programs" / "Ollama" / "ollama.exe"
    return default if default.exists() else None


def ollama_running() -> bool:
    try:
        with urllib.request.urlopen(f"{OLLAMA_URL}/api/version", timeout=2):
            return True
    except OSError:
        return False


def ollama_models() -> set[str]:
    with urllib.request.urlopen(f"{OLLAMA_URL}/api/tags", timeout=5) as r:
        return {m["name"] for m in json.load(r).get("models", [])}


def setup_ollama(yes: bool, skip_models: bool) -> None:
    host = os.environ.get("OLLAMA_HOST", "")
    if host and not host.split("//")[-1].startswith(("127.0.0.1", "localhost")):
        fail(f"環境変数 OLLAMA_HOST が「{host}」になっています。端末の外からAIに接続できてしまうため、"
             "この設定を消してから実行してください。")
    exe = find_ollama()
    if exe is None:
        say("AIの実行環境（Ollama）が入っていません。")
        if shutil.which("winget") and ask("winget で Ollama（Ollama Inc. の署名付き）を入れますか？", yes):
            run_live(["winget", "install", "--id", "Ollama.Ollama", "-e",
                      "--accept-source-agreements", "--accept-package-agreements"])
            exe = find_ollama()
        if exe is None:
            fail("Ollama を入れてから、もう一度このセットアップを実行してください。\n"
                 "   入手先: https://ollama.com/download/windows")
    say(f"Ollama: {exe}")
    if not ollama_running():
        say("Ollama を起動しています…")
        env = dict(os.environ, OLLAMA_HOST="127.0.0.1:11434")
        flags = getattr(subprocess, "CREATE_NO_WINDOW", 0) | getattr(subprocess, "DETACHED_PROCESS", 0)
        subprocess.Popen([str(exe), "serve"], env=env, creationflags=flags,
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        for _ in range(60):
            if ollama_running():
                break
            time.sleep(0.5)
        else:
            fail("Ollama を起動できませんでした。PCを再起動してから、もう一度実行してください。")
    if skip_models:
        say("AIモデルのダウンロードは飛ばしました（--skip-models）。")
        return
    have = ollama_models()
    for m in OLLAMA_MODELS:
        if m in have:
            say(f"AIモデル {m} はあります。")
            continue
        say(f"AIモデル {m} をダウンロードしています（数GB。回線によって数分〜数十分）…")
        models_dir = Path(os.environ.get("OLLAMA_MODELS") or Path.home() / ".ollama" / "models")
        if not download_with_watchdog([str(exe), "pull", m], models_dir):
            fail(f"AIモデル {m} をダウンロードできませんでした。インターネット接続を確かめて、もう一度実行してください。")
    say("AIモデルの準備ができました。")


def setup_asr(skip_models: bool, with_medium: bool) -> None:
    if skip_models:
        say("音声認識モデルのダウンロードは飛ばしました（--skip-models）。")
        return
    # hf_xet（ネイティブDLL）を使わない。通信が止まったら30秒で打ち切る（見張りがやり直す）
    env = dict(os.environ, HF_HUB_DISABLE_XET="1", HF_HUB_DOWNLOAD_TIMEOUT="30", HF_HUB_ETAG_TIMEOUT="30",
               HF_HUB_VERBOSITY="error", PYTHONWARNINGS="ignore")  # 英語の警告を画面に出さない
    env.pop("HF_HUB_OFFLINE", None)
    for name in [ASR_MODEL] + (["medium"] if with_medium else []):
        if (ROOT / "models" / "whisper" / name / "model.bin").exists():
            say(f"音声認識モデル {name} はあります。")
            continue
        say(f"音声認識モデル {name} をダウンロードしています（約1.5GB）…")
        ok = download_with_watchdog(
            [str(VENV_PY), "-c", f"from accident_report.speech.asr import Transcriber; Transcriber('{name}')"],
            ROOT / "models" / "whisper" / name, env=env)
        if not ok:
            fail(f"音声認識モデル {name} をダウンロードできませんでした。もう一度実行してください。")
    say("音声認識モデルの準備ができました。")


def check_templates_and_mic() -> None:
    for t in ("notice_template.xlsx", "detail_template.xlsx"):
        if not (ROOT / "templates" / t).exists():
            fail(f"帳票のテンプレートがありません: templates/{t}")
    say("帳票のテンプレートがあります。")
    p = run([str(VENV_PY), "-c", "import sounddevice as sd; print(sd.query_devices(kind='input')['name'])"],
            check=False)
    if p.returncode == 0 and p.stdout.strip():
        say(f"マイク: {p.stdout.strip().splitlines()[-1]}")
    else:
        say("△ マイクが見つかりません。音声入力を使うには、Windows の設定でマイクを有効にしてください"
            "（キーボード入力だけでも使えます）。")


def make_shortcut(yes: bool) -> None:
    desktop = Path(os.environ.get("USERPROFILE", "")) / "Desktop"
    lnk = desktop / f"{APP_NAME}.lnk"
    if lnk.exists():
        say("デスクトップのショートカットはあります。")
        return
    if not desktop.exists() or not ask("デスクトップにアプリのショートカットを作りますか？", yes):
        return
    ps = (f"$s=(New-Object -ComObject WScript.Shell).CreateShortcut('{lnk}');"
          f"$s.TargetPath='{VENV_PYW}';$s.Arguments='-m accident_report.app';"
          f"$s.WorkingDirectory='{ROOT}';$s.Description='{APP_NAME}';$s.Save()")
    p = run(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", ps], check=False)
    say("デスクトップにショートカットを作りました。" if p.returncode == 0 and lnk.exists()
        else "△ ショートカットを作れませんでした。start_app.pyw をダブルクリックして起動してください。")


def main() -> None:
    ap = argparse.ArgumentParser(description=f"{APP_NAME}（パイロット版）のセットアップ")
    ap.add_argument("--yes", action="store_true")
    ap.add_argument("--skip-models", action="store_true")
    ap.add_argument("--with-medium", action="store_true")
    ap.add_argument("--no-shortcut", action="store_true")
    args = ap.parse_args()
    global PAUSE_AT_END
    # 引数なしで対話的に起動された（＝ダブルクリック）ときは、最後に Enter を待つ
    PAUSE_AT_END = not args.yes and sys.stdin is not None and sys.stdin.isatty()
    log("=" * 60)
    say(f"{APP_NAME}（パイロット版）のセットアップを始めます。インターネットに接続しておいてください。")
    total = 7
    step(1, total, "端末の確認")
    check_environment()
    step(2, total, "Python の部品")
    setup_venv()
    step(3, total, "部品の読み込み確認")
    check_imports()
    step(4, total, "AI（Ollama とモデル）")
    setup_ollama(args.yes, args.skip_models)
    step(5, total, "音声認識モデル")
    setup_asr(args.skip_models, args.with_medium)
    step(6, total, "テンプレートとマイク")
    check_templates_and_mic()
    step(7, total, "ショートカット")
    if args.no_shortcut:
        say("ショートカットは作りません（--no-shortcut）。")
    else:
        make_shortcut(args.yes)
    say("\n○ セットアップが終わりました。")
    say("   起動: デスクトップの「事故報告書 作成支援」、または このフォルダーの start_app.pyw をダブルクリック")
    say("   これ以降はインターネットに接続しなくても使えます。入力した内容は、この PC の中（data フォルダー）にだけ保存されます。")
    pause_if_double_clicked()


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        say("\n中断しました。もう一度実行すると続きから進みます。")
        sys.exit(1)
    except Exception as e:  # 想定外のエラーも、画面が閉じる前に読めるようにする
        import traceback

        log(traceback.format_exc())
        say(f"\n×  想定外のエラーが起きました: {type(e).__name__}: {e}")
        say(f"   この画面の内容と {LOG} を開発元にお送りください。")
        pause_if_double_clicked()
        sys.exit(1)
