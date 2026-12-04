"""総務省「全国地方公共団体コード」の CSV から mumei/framing/dict/gazetteer.yaml を作り直す。

使い方:
  1. 総務省のサイトから「全国地方公共団体コード」の一覧（Excel）をダウンロードし、CSV（UTF-8）で保存する
     列: 団体コード, 都道府県名（漢字）, 市区町村名（漢字）, ... のような形式
  2. python tools/build_gazetteer.py path/to/codes.csv

市区町村名が空の行（都道府県そのもの）は、都道府県名だけを登録する。
"""
from __future__ import annotations

import csv
import sys
from collections import defaultdict
from pathlib import Path

import yaml

OUT = Path(__file__).resolve().parent.parent / "mumei" / "framing" / "dict" / "gazetteer.yaml"


def main(path: str) -> None:
    pref_cities: dict[str, list[str]] = defaultdict(list)
    with open(path, encoding="utf-8-sig") as f:
        reader = csv.reader(f)
        header = next(reader)
        pi = next(i for i, h in enumerate(header) if "都道府県名" in h and "カナ" not in h)
        ci = next(i for i, h in enumerate(header) if "市区町村名" in h and "カナ" not in h)
        for row in reader:
            pref, city = row[pi].strip(), row[ci].strip()
            if not pref:
                continue
            pref_cities.setdefault(pref, [])
            if city and city not in pref_cities[pref]:
                pref_cities[pref].append(city)
    header_comment = "# tools/build_gazetteer.py で総務省の全国地方公共団体コードから生成\n"
    OUT.write_text(header_comment + yaml.safe_dump(dict(pref_cities), allow_unicode=True, sort_keys=False), encoding="utf-8")
    print(f"wrote {OUT} ({sum(len(v) for v in pref_cities.values())} municipalities)")


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    main(sys.argv[1])
