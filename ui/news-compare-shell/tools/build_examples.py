"""examples/data/*.json を index.html の #news-data に埋め込んで、examples/*.html を作る。

使い方（shell フォルダで）:  python -I tools/build_examples.py
"""

import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SLOT = '<script type="application/json" id="news-data"></script>'


def main() -> int:
    template = (ROOT / "index.html").read_text(encoding="utf-8")
    if SLOT not in template:
        print("index.html に空の #news-data が見つかりません", file=sys.stderr)
        return 1
    # examples/ から見た相対パスに直す
    template = template.replace('href="assets/', 'href="../assets/').replace('src="assets/', 'src="../assets/')
    out_dir = ROOT / "examples"
    for src in sorted((out_dir / "data").glob("*.json")):
        data = json.loads(src.read_text(encoding="utf-8"))
        body = json.dumps(data, ensure_ascii=False, indent=2).replace("</", "<\\/")
        html = template.replace(SLOT, f'<script type="application/json" id="news-data">\n{body}\n</script>', 1)
        html = re.sub(r"<title>.*?</title>", f"<title>見本：{data.get('query', src.stem)}｜ニュース比べ読み</title>", html, count=1)
        dest = out_dir / f"{src.stem}.html"
        dest.write_text(html, encoding="utf-8", newline="\n")
        print("作成:", dest.relative_to(ROOT))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
