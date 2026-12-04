"""抽出器2: 誰に語らせているか（情報源）。

パターン:
  (話者)は「…」と(述べた|話した|批判した …)
  「…」と(話者)は(述べた …)
  (話者)によると / によれば
  (話者)は…と(発表した|明らかにした|説明した …)   ← 引用符なしの間接話法
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from functools import lru_cache
from typing import Optional

from . import dicts
from .quotes import split_quotes

AGE_RE = re.compile(r"[（(]\d{1,3}[）)]")
LEADING = re.compile(r"^(また|一方|さらに|これに対し|こうした中|ただ|しかし|その上で)、?")


@dataclass
class SourceResult:
    speaker: str
    category: str
    stance: str
    verb: Optional[str]
    pattern: str


@lru_cache(maxsize=1)
def _dict():
    d = dicts.load("sources")
    verbs = [(stance, v) for stance, vs in d["verbs"].items() for v in vs]
    verbs.sort(key=lambda x: -len(x[1]))
    return d["categories"], verbs


def _verb_re() -> str:
    _, verbs = _dict()
    return "|".join(re.escape(v) for _, v in verbs)


def _clean_speaker(s: str) -> str:
    s = s.strip(" 、,")
    s = LEADING.sub("", s)
    if "、" in s:
        s = s.split("、")[-1]
    return s.strip()


def categorize(speaker: str) -> str:
    """日本語の名詞句は末尾が主要部なので、話者句の末尾に近い位置で当たった語の分類を採用する。

    例: 「県内の運送会社の社長」→「県」より「社長」が後ろにあるので 企業・団体。
    「匿名」の語（関係者・筋）はどこにあっても優先する。年齢表記（45）は市民・当事者。
    """
    cats, _ = _dict()
    if AGE_RE.search(speaker):
        return "市民・当事者"
    best = (-1, len(cats), "その他")
    for rank, c in enumerate(cats):
        for k in c["keywords"]:
            pos = speaker.rfind(k)
            if pos < 0:
                continue
            if c["name"] == "匿名":
                return "匿名"
            end = pos + len(k)
            if (end, -rank) > (best[0], -best[1]):
                best = (end, rank, c["name"])
    return best[2]


def stance_of(verb: Optional[str]) -> str:
    if not verb:
        return "中立"
    _, verbs = _dict()
    for stance, v in verbs:
        if verb.startswith(v) or v in verb:
            return stance
    return "中立"


def extract(text: str) -> list[SourceResult]:
    nar = split_quotes(text).narrative
    vre = _verb_re()
    out: list[SourceResult] = []

    # 1. (話者)は「Q」と(動詞)
    for m in re.finditer(rf"([^。「」]{{1,40}}?)(?:は|が)、?「Q」(?:と|って)、?[^。「」]{{0,12}}?({vre})", nar):
        sp = _clean_speaker(m.group(1))
        out.append(SourceResult(sp, categorize(sp), stance_of(m.group(2)), m.group(2), "quote_after_speaker"))
    # 2. 「Q」と(話者)は(動詞)
    if not out:
        for m in re.finditer(rf"「Q」と、?([^。「」]{{1,40}}?)(?:は|が)、?[^。「」]{{0,12}}?({vre})", nar):
            sp = _clean_speaker(m.group(1))
            out.append(SourceResult(sp, categorize(sp), stance_of(m.group(2)), m.group(2), "quote_before_speaker"))
    # 3. (話者)によると
    for m in re.finditer(r"([^。「」、]{1,30}?)(?:によると|によれば|の話では)", nar):
        sp = _clean_speaker(m.group(1))
        out.append(SourceResult(sp, categorize(sp), "中立", None, "according_to"))
    # 4. 間接話法: 文頭の (話者)は … と(発表した等)
    if not out:
        m = re.match(rf"^([^。「」]{{1,30}}?)は、?[^。]*と({vre})", nar)
        if m:
            sp = _clean_speaker(m.group(1))
            out.append(SourceResult(sp, categorize(sp), stance_of(m.group(2)), m.group(2), "indirect"))
    return [r for r in out if r.speaker]
