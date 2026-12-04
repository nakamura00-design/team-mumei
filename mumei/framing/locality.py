"""抽出器3: 地元の視点。

- 各社の地域（holders.yaml）と、文中の地名（gazetteer.yaml）・地元を指す語（県内・本県など）を突き合わせる
- 出来事の起きた地域は、コアの FU に出てくる地名から決める
- 判定:
    出来事の地域 ≠ その社の地域 で、文中にその社の地域が出てくる → 地元への波及
    出来事の地域 = その社の地域 で、文中にその社の地域が出てくる → 現地密着
"""
from __future__ import annotations

from collections import Counter
from dataclasses import dataclass
from typing import Optional

from ..nlp import tokenize
from . import dicts

LOCAL_MARKERS = ("県内", "本県", "県民", "県出身", "県関係", "地元", "府内", "道内", "府民", "道民")


@dataclass
class LocalityResult:
    tag: Optional[str]           # 地元への波及 | 現地密着 | None
    prefs: list[str]
    evidence: list[str]


def places(text: str) -> list[tuple[str, str]]:
    """(地名, 都道府県)"""
    gz = dicts.gazetteer()
    out = []
    toks = tokenize(text)
    for t in toks:
        if t.surface in gz and (t.is_proper or t.surface.endswith(("県", "府", "都", "道", "市", "町", "村"))):
            out.append((t.surface, gz[t.surface]))
    # 形態素で分かれてしまう複合地名（例: 南アルプス市）を文字列でも拾う
    for name, pref in gz.items():
        if len(name) >= 3 and name in text and all(name != p for p, _ in out):
            out.append((name, pref))
    return out


def event_regions(texts: list[str], top_ratio: float = 0.5) -> list[str]:
    cnt = Counter(pref for t in texts for _, pref in places(t))
    if not cnt:
        return []
    mx = max(cnt.values())
    return [p for p, c in cnt.items() if c >= mx * top_ratio]


def classify(text: str, hid: str, event_prefs: list[str]) -> LocalityResult:
    home = [r for r in dicts.holder_region(hid) if r != "全国"]
    if not home:
        return LocalityResult(None, [], [])
    found = places(text)
    prefs = sorted({p for _, p in found})
    evidence = [n for n, p in found if p in home]
    markers = [m for m in LOCAL_MARKERS if m in text]
    evidence += markers
    if not evidence:
        return LocalityResult(None, prefs, [])
    if set(home) & set(event_prefs):
        return LocalityResult("現地密着", prefs, evidence)
    return LocalityResult("地元への波及", prefs, evidence)
