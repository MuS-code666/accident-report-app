"""パイロット版の配布フォルダー（と zip）を作る。

    .venv\\Scripts\\python tools\\make_dist.py

入れるもの（許可リスト方式。ここにない物は入らない）:
  src/（__pycache__ を除く）, config/, templates/（検査に通った空欄テンプレートだけ）,
  setup_app.py, start_app.pyw, requirements-lock.txt, セットアップ手順.txt
  （.bat は入れない。インターネットから入手したバッチファイルはスマートアプリコントロールに止められる）
入れないもの: data/（案件DB・録音・図）, output/, models/, .venv/, 事故報告書.xlsx（実データ）,
  tests/, prototypes/, .git など。

テンプレートの検査（ひとつでも当てはまれば中止）:
  - 項目名として決めた文字以外のセルの値がある（氏名・事故内容が残っていないか）
  - 画像・図形・コメントがある、作成者などの文書情報が残っている
"""

from __future__ import annotations

import shutil
import sys
import zipfile
from datetime import date
from pathlib import Path

import openpyxl

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from accident_report import EDITION, __version__  # noqa: E402

# テンプレートに残ってよい文字（項目名だけ）
ALLOWED = {
    "notice_template.xlsx": {
        "事　故　報　告　書", "日時", "　　　年　　　月　　　日　　　時頃",
        "氏名", "場所", "どのような作業", "運搬（車輌・フォーク）・積降し・選別・破砕・その他（核等作業に○）",
        "事故概要及び略図", "発生原因分かる範囲で", "考えうる対策案",
    },
    "detail_template.xlsx": {
        "事　故　報　告　書", "日時", "氏名", "場所", "作業内容", "事故概要及び略図", "原因",
        "再発\n防止対策", "リスク\n評価点", "重篤度", "可能性", "頻度", "リスクレベル", "対応期限", "対策前", "対策後",
        "相手情報", "その他", "社長", "役員", "職長",
    },
}
FILES = ["setup_app.py", "start_app.pyw", "requirements-lock.txt"]
DIRS = ["src", "config"]


def check_template(path: Path) -> list[str]:
    problems = []
    wb = openpyxl.load_workbook(path)
    allowed = ALLOWED[path.name]
    for ws in wb.worksheets:
        if ws._images or getattr(ws, "_charts", None):
            problems.append(f"{ws.title}: 画像・図形がある")
        for row in ws.iter_rows():
            for c in row:
                if c.value is not None and str(c.value) not in allowed:
                    problems.append(f"{ws.title}!{c.coordinate}: 項目名以外の値 {str(c.value)[:20]!r}")
                if c.comment:
                    problems.append(f"{ws.title}!{c.coordinate}: コメントがある")
    with zipfile.ZipFile(path) as z:
        if any(n.startswith(("xl/media/", "xl/drawings/", "xl/comments")) for n in z.namelist()):
            problems.append("画像・図形・コメントのファイルが残っている")
    p = wb.properties
    for name in ("creator", "lastModifiedBy", "title", "subject", "description", "keywords"):
        if getattr(p, name) and getattr(p, name) != "openpyxl":  # openpyxl が保存時に自動で入れる値は問題なし
            problems.append(f"文書情報 {name} が残っている: {getattr(p, name)!r}")
    return problems


def main() -> int:
    name = f"事故報告アプリ_{EDITION}_{__version__}_{date.today():%Y%m%d}"
    out = ROOT / "dist" / name
    if out.exists():
        shutil.rmtree(out)
    out.mkdir(parents=True)

    for t in ALLOWED:
        src = ROOT / "templates" / t
        if not src.exists():
            print(f"テンプレートがありません: {src}（python tools/make_templates.py 事故報告書.xlsx で作る）")
            return 1
        problems = check_template(src)
        if problems:
            print(f"× {t} に個別情報が残っている可能性があるため、配布フォルダーを作りません:")
            print("\n".join(f"   - {x}" for x in problems))
            return 1
        (out / "templates").mkdir(exist_ok=True)
        shutil.copy2(src, out / "templates" / t)
        print(f"○ {t}: 検査に合格（項目名だけ）")

    for d in DIRS:
        shutil.copytree(ROOT / d, out / d, ignore=shutil.ignore_patterns("__pycache__", "*.pyc", "*.egg-info"))
    for f in FILES:
        shutil.copy2(ROOT / f, out / f)
    shutil.copy2(ROOT / "docs" / "pilot" / "セットアップ手順.txt", out / "セットアップ手順.txt")

    # 念のため、実データになりうる物が入っていないことを確かめる
    banned_ext = {".wav", ".db", ".sqlite", ".png", ".bin", ".gguf"}
    for p in out.rglob("*"):
        if p.suffix.lower() in banned_ext or (p.suffix.lower() == ".xlsx" and p.parent.name != "templates"):
            print(f"× 配布してはいけないファイルが入っています: {p.relative_to(out)}")
            return 1

    zip_path = shutil.make_archive(str(out), "zip", root_dir=out.parent, base_dir=out.name)
    files = sum(1 for p in out.rglob("*") if p.is_file())
    print(f"\n配布フォルダー: {out}（{files} ファイル）\nzip: {zip_path}")
    return 0


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    sys.exit(main())
