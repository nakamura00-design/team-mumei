"""文分割と正規化。「」の中では分割しない。"""
from __future__ import annotations

from ..models import Article, Sentence
from ..nlp import normalize

OPEN, CLOSE = "「『（(", "」』）)"
ENDERS = "。！？!?"
LEAD_N = 2
# 日本語の新聞記事は 1 文が長く、同じ事実が前後の別情報に埋もれて類似度が下がる。
# CLAUSE_SPLIT_LEN 字を超える文は、読点（「」の外）で節に分けて対応付けの単位にする。
CLAUSE_SPLIT_LEN = 60
CLAUSE_MIN_LEN = 15


def split_sentences(text: str) -> list[str]:
    """句点と改行で区切る（「」の中の句点では区切らない）。同じ文の重複は 1 つにする。"""
    out: list[str] = []
    for line in text.splitlines():
        for s in _split_line(normalize(line)):
            if s not in out:
                out.append(s)
    return out


def _split_line(text: str) -> list[str]:
    out, buf, depth = [], [], 0
    for ch in text:
        buf.append(ch)
        if ch in OPEN:
            depth += 1
        elif ch in CLOSE:
            depth = max(0, depth - 1)
        elif ch in ENDERS and depth == 0:
            s = "".join(buf).strip()
            if s:
                out.append(s)
            buf = []
    rest = "".join(buf).strip()
    if rest:
        out.append(rest)
    return [s for s in out if len(s) >= 4]


def split_clauses(sentence: str, min_len: int = CLAUSE_MIN_LEN) -> list[str]:
    """読点（「」の外）で節に分ける。短すぎる節は前の節につなぐ。"""
    parts, buf, depth = [], [], 0
    for ch in sentence:
        buf.append(ch)
        if ch in OPEN:
            depth += 1
        elif ch in CLOSE:
            depth = max(0, depth - 1)
        elif ch == "、" and depth == 0:
            parts.append("".join(buf))
            buf = []
    if buf:
        parts.append("".join(buf))
    out: list[str] = []
    for p in parts:
        if out and (len(p) < min_len or len(out[-1]) < min_len):
            out[-1] += p
        else:
            out.append(p)
    return out


def segment(articles: list[Article]) -> list[Sentence]:
    sents: list[Sentence] = []
    for a in articles:
        if a.title:
            t = normalize(a.title)
            sents.append(Sentence(len(sents), a.aid, a.hid, a.vid, -1, "title", a.title, t, full=a.title))
        for pos, s in enumerate(split_sentences(a.body)):
            role = "lead" if pos < LEAD_N else "body"
            units = split_clauses(s) if len(s) > CLAUSE_SPLIT_LEN else [s]
            for k, u in enumerate(units):
                sents.append(Sentence(len(sents), a.aid, a.hid, a.vid, pos, role, u, normalize(u), full=s, clause=k))
    return sents
