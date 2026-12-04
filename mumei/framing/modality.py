"""抽出器1: 事実か意見か（文末のモダリティ）。"""
from __future__ import annotations

import re
from dataclasses import dataclass
from functools import lru_cache
from typing import Optional

from . import dicts
from .quotes import split_quotes

DEFAULT = "断定"


@dataclass
class ModalityResult:
    category: str
    opinion: bool
    evidence: Optional[str]


@lru_cache(maxsize=1)
def _compiled():
    d = dicts.load("modality")
    cats = [(c["name"], bool(c.get("opinion")), [re.compile(p) for p in c["patterns"]]) for c in d["categories"]]
    titles = [re.compile(p) for p in d.get("opinion_title_patterns", [])]
    return int(d.get("tail_chars", 25)), cats, titles


def classify(text: str) -> ModalityResult:
    tail_n, cats, _ = _compiled()
    narrative = split_quotes(text).narrative
    tail = narrative.rstrip("。．.！!？? ")[-tail_n:]
    # 「〜と述べた」のように地の文が引用で終わる文は、話者の発言を伝える事実の記述
    for name, opinion, pats in cats:
        for p in pats:
            m = p.search(tail)
            if m:
                return ModalityResult(name, opinion, m.group(0))
    return ModalityResult(DEFAULT, False, None)


def is_opinion_article(title: str) -> Optional[str]:
    _, _, titles = _compiled()
    for p in titles:
        m = p.search(title or "")
        if m:
            return m.group(0)
    return None
