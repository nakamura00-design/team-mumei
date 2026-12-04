"""文分割と正規化。「」の中では分割しない。"""
from __future__ import annotations

from ..models import Article, Sentence
from ..nlp import normalize

OPEN, CLOSE = "「『（(", "」』）)"
ENDERS = "。！？!?"
LEAD_N = 2


def split_sentences(text: str) -> list[str]:
    text = normalize(text)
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


def segment(articles: list[Article]) -> list[Sentence]:
    sents: list[Sentence] = []
    for a in articles:
        if a.title:
            sents.append(Sentence(len(sents), a.aid, a.hid, a.vid, -1, "title", a.title, normalize(a.title)))
        for pos, s in enumerate(split_sentences(a.body)):
            role = "lead" if pos < LEAD_N else "body"
            sents.append(Sentence(len(sents), a.aid, a.hid, a.vid, pos, role, s, normalize(s)))
    return sents
