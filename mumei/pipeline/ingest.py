"""① チャンクから記事を復元し、比較対象の記事を選ぶ。"""
from __future__ import annotations

import hashlib
import re
from collections import defaultdict
from typing import Optional

from ..models import Article, Chunk
from ..nlp import normalize
from .syndication import containment

MIN_OVERLAP = 8
# 同じ記事の中で、ほぼ同じ内容のチャンク（語順や言い回しだけ違う）は 1 つにまとめる。
# 転載検出（5-gram）より言い換えに強い 3-gram で見る
NEAR_DUP = 0.7
NEAR_DUP_N = 3


URL_RE = re.compile(r"https?://\S+")


def normalize_keep_lines(text: str) -> str:
    """改行（段落・写真説明の区切り）は残して正規化する。本文に紛れ込んだ URL は除く。"""
    lines = [normalize(URL_RE.sub(" ", line)) for line in text.splitlines()]
    return "\n".join(line for line in lines if line)


def _overlap(a: str, b: str) -> int:
    """a の末尾と b の先頭が重なる最大文字数。"""
    m = min(len(a), len(b))
    for k in range(m, MIN_OVERLAP - 1, -1):
        if a.endswith(b[:k]):
            return k
    return 0


def merge_chunks(texts: list[str]) -> str:
    """順序情報のないチャンク列を、重なりを手がかりに 1 本の本文につなぐ。"""
    parts: list[str] = []
    for t in texts:
        t = normalize_keep_lines(t)
        if not t:
            continue
        if any(t in p for p in parts):
            continue
        parts = [p for p in parts if p not in t]
        # ほぼ同じ内容のチャンクがあれば、長いほうを残す（短いほうに含まれない続きを捨てないため）
        dup = [p for p in parts if containment(t, p, NEAR_DUP_N) >= NEAR_DUP]
        if dup:
            longest = max(dup + [t], key=len)
            parts = [p for p in parts if p not in dup] + [longest]
            continue
        parts.append(t)
    # 貪欲に重なりの大きい組からつなぐ
    while len(parts) > 1:
        best = (0, -1, -1)
        for i, a in enumerate(parts):
            for j, b in enumerate(parts):
                if i != j:
                    k = _overlap(a, b)
                    if k > best[0]:
                        best = (k, i, j)
        k, i, j = best
        if k == 0:
            break
        merged = parts[i] + parts[j][k:]
        parts = [p for n, p in enumerate(parts) if n not in (i, j)] + [merged]
    return "\n".join(parts)


def _aid(hid: str, url: str, title: str) -> str:
    return "a_" + hashlib.sha1(f"{hid}|{url}|{title}".encode()).hexdigest()[:10]


def build_articles(chunks: list[Chunk], purposes: Optional[set[str]] = None) -> list[Article]:
    groups: dict[tuple, list[Chunk]] = defaultdict(list)
    for c in chunks:
        if purposes and c.purposes and not (set(c.purposes) & purposes):
            continue
        key = (c.hid or "", c.src_url or "", c.title or "")
        groups[key].append(c)
    arts = []
    for (hid, url, title), cs in groups.items():
        body = merge_chunks([c.body for c in cs])
        if not body:
            continue
        arts.append(
            Article(
                aid=_aid(hid, url, title),
                hid=hid,
                source=cs[0].src_name or hid,
                url=url,
                title=normalize(title or ""),
                pub=cs[0].pub,
                body=body,
                score=max(c.score for c in cs),
            )
        )
    return arts


def select_articles(articles: list[Article], max_articles: int = 6, per_holder: int = 1) -> list[Article]:
    """関連度の高い順に、1 社あたり per_holder 本まで選ぶ。"""
    out, count = [], defaultdict(int)
    for a in sorted(articles, key=lambda x: -x.score):
        if count[a.hid] >= per_holder:
            continue
        out.append(a)
        count[a.hid] += 1
        if len(out) >= max_articles:
            break
    return out
