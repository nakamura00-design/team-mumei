"""手元の CSV（チームのツールの出力）から記事を作る。動作確認用。

受け取った CSV はその場で分析に使うだけで、保存しない。
対応する列: 新聞社, 区分（「本文」の行だけ使う。列がなければ全行）, 内容 または 本文, 掲載日 または 掲載日時,
            記事タイトル または タイトル, URL, 類似度 または 関連度
"""
from __future__ import annotations

import csv
import io
import re

from .framing import dicts
from .models import Article, Chunk
from .pipeline.ingest import build_articles, select_articles


def chunks_from_csv(text: str) -> list[Chunk]:
    name2hid = {v["name"]: k for k, v in dicts.holders().items()}
    chunks: list[Chunk] = []
    for r in csv.DictReader(io.StringIO(text.lstrip("﻿"))):
        if r.get("区分", "本文") != "本文" or not r.get("新聞社"):
            continue
        body = r.get("内容") or r.get("本文") or ""
        pub = (r.get("掲載日") or r.get("掲載日時") or "").strip()
        if pub and "T" not in pub:
            pub += "T00:00:00+09:00"
        score = r.get("類似度") or r.get("関連度") or "0"
        try:
            score_f = float(score)
        except ValueError:
            score_f = 0.0
        for part in re.split(r"\n\s*\n", body):
            if part.strip():
                chunks.append(
                    Chunk(part.strip(), r.get("記事タイトル") or r.get("タイトル"), pub or None, r["新聞社"],
                          r.get("URL") or None, name2hid.get(r["新聞社"], r["新聞社"]), score_f)
                )
    return chunks


def articles_from_csv(text: str, max_articles: int = 6) -> list[Article]:
    return select_articles(build_articles(chunks_from_csv(text)), max_articles=max_articles)


def query_from_csv(text: str) -> str:
    for r in csv.DictReader(io.StringIO(text.lstrip("﻿"))):
        if r.get("入力文"):
            return r["入力文"]
    return "CSV の記事"
