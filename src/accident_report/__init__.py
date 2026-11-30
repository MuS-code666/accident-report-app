"""AIインタビュー型・工場内事故報告書作成支援アプリ。"""

from pathlib import Path

__version__ = "0.1.0"
EDITION = "パイロット版"

PROJECT_ROOT = Path(__file__).resolve().parents[2]
CONFIG_DIR = PROJECT_ROOT / "config"
