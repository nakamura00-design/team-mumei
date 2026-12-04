"""ruri-v3 で切り分けを確認し、しきい値（floor_hi / floor_lo）を決めるための表示をする。何も保存しない。

使い方（リポジトリのフォルダで）:
  python tools/check_ruri.py                 # 架空サンプルで確認
  python tools/check_ruri.py 読み比べ.csv     # CSV（チームのツールの出力）の「本文」行で確認

表示するもの:
  - 使った埋め込みとしきい値、コア / 部分 / 要確認の FU
  - 記事をまたいだ「各単位の最も近い相手」の類似度（同じ事実のペアがどのくらいの値になるかを見る）
"""
from __future__ import annotations

import csv
import os
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
os.environ.setdefault("MUMEI_EMBEDDER", "ruri")

import numpy as np  # noqa: E402

from mumei.analyze import analyze_articles, drop_date_outliers  # noqa: E402
from mumei.demo_data import sample_articles  # noqa: E402
from mumei.framing import dicts  # noqa: E402
from mumei.models import Chunk  # noqa: E402
from mumei.pipeline.embed import get_embedder  # noqa: E402
from mumei.pipeline.ingest import build_articles, select_articles  # noqa: E402
from mumei.pipeline.segment import segment  # noqa: E402
from mumei.pipeline.syndication import assign_voices  # noqa: E402


def load_csv(path: str):
    name2hid = {v["name"]: k for k, v in dicts.holders().items()}
    chunks = []
    with open(path, encoding="utf-8-sig") as f:
        for r in csv.DictReader(f):
            if r.get("区分", "本文") != "本文":
                continue
            body = r.get("内容") or r.get("本文") or ""
            pub = r.get("掲載日") or r.get("掲載日時") or ""
            if pub and "T" not in pub:
                pub += "T00:00:00+09:00"
            for part in re.split(r"\n\s*\n", body):
                if part.strip():
                    chunks.append(Chunk(part.strip(), r.get("記事タイトル") or r.get("タイトル"), pub or None,
                                        r["新聞社"], r.get("URL"), name2hid.get(r["新聞社"], r["新聞社"]),
                                        float(r.get("類似度") or r.get("関連度") or 0)))
    return select_articles(build_articles(chunks))


def main() -> None:
    arts = load_csv(sys.argv[1]) if len(sys.argv) > 1 else sample_articles()
    emb = get_embedder()
    print(f"埋め込み: {emb.name}  （floor_hi={emb.floor_hi}, floor_lo={emb.floor_lo}, floor_topic={emb.floor_topic}）")
    if emb.name != "ruri-v3":
        print("!! ruri-v3 が読み込めていません。pip install sentence-transformers \"transformers>=4.48\" torch を確認してください")

    res = analyze_articles([a for a in arts], embedder=emb, debug=True)
    print("しきい値（実際に使った値）:", res["meta"]["thresholds"])
    for w in res["warnings"]:
        print("警告:", w)
    names = {a["aid"]: a["name"] for a in res["articles"]}
    sent = {s["sid"]: s for s in res["debug"]["sentences"]}
    print("\n== コア / 部分 / 要確認 ==")
    for f in res["facts"]:
        if f["cls"] == "skirt":
            continue
        print(f"[{f['cls']}] 支持{f['support']} {'・'.join(f['label'][:4])}  {f['names']}")
        for m in res["debug"]["fu_members"][f["fid"]]:
            print("     ", names[sent[m]["aid"]], "|", sent[m]["text"][:40])

    # 記事をまたいだ最近傍の類似度（同じ事実のペアがどのくらいの値かを見る）
    kept, _ = drop_date_outliers(arts)
    assign_voices(kept)
    units = [s for s in segment(kept) if s.role != "title"]
    E = emb.encode([s.norm for s in units])
    S = E @ E.T
    print("\n== 各単位の、他社で最も近い単位（類似度の高い順） ==")
    rows = []
    for i, s in enumerate(units):
        cand = [(float(S[i, j]), j) for j, t in enumerate(units) if t.aid != s.aid]
        if cand:
            v, j = max(cand)
            rows.append((v, s, units[j]))
    for v, s, t in sorted(rows, key=lambda x: -x[0])[:25]:
        print(f"{v:.3f}  {dicts.holder_name(s.hid)}|{s.text[:28]}  ↔  {dicts.holder_name(t.hid)}|{t.text[:28]}")
    allv = np.array([v for v, _, _ in rows])
    if len(allv):
        print(f"\n最近傍の類似度: 最大 {allv.max():.3f} / 中央値 {np.median(allv):.3f} / 最小 {allv.min():.3f}")


if __name__ == "__main__":
    main()
