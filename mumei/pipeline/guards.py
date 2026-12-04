"""⑤ 誤った対応を止めるガード。

埋め込みは「死者3人」と「死者5人」をほぼ同じ文とみなしてしまう。対応した文の組に対して
  - 数値と単位: 単位が同じで値が違う → 食い違い (conflict)
  - 否定: 文末の述語の否定が片方だけ → 食い違い
  - 固有名詞: 人名が両方にあって、まったく重ならない → 対応を解除
を機械的に確認する。
"""
from __future__ import annotations

import re
from typing import Optional

from ..nlp import normalize, proper_nouns, tokenize

# 件数・量の単位（日付や時刻は書き方の違いで誤検出しやすいので除外）
UNITS = [
    "億円", "万円", "円", "万人", "千人", "人", "件", "棟", "戸", "世帯", "台", "隻", "機", "回",
    "%", "ポイント", "キロ", "km", "メートル", "m", "ミリ", "トン", "ヘクタール", "歳", "カ所", "か所", "校", "社",
]
_UNIT_RE = "|".join(sorted(map(re.escape, UNITS), key=len, reverse=True))
_KANJI_DIGITS = {"〇": 0, "一": 1, "二": 2, "三": 3, "四": 4, "五": 5, "六": 6, "七": 7, "八": 8, "九": 9}
_KANJI_UNITS = {"十": 10, "百": 100, "千": 1000}
NUM_RE = re.compile(rf"([0-9][0-9,]*(?:\.[0-9]+)?|[〇一二三四五六七八九十百千]+)\s*(万|億)?\s*({_UNIT_RE})")


def kanji_to_int(s: str) -> Optional[int]:
    total, cur = 0, 0
    for ch in s:
        if ch in _KANJI_DIGITS:
            cur = _KANJI_DIGITS[ch]
        elif ch in _KANJI_UNITS:
            total += (cur or 1) * _KANJI_UNITS[ch]
            cur = 0
        else:
            return None
    return total + cur


def numbers(text: str) -> dict[str, set[float]]:
    """{単位: {値, ...}}"""
    out: dict[str, set[float]] = {}
    for num, big, unit in NUM_RE.findall(normalize(text)):
        if num[0].isdigit():
            v = float(num.replace(",", ""))
        else:
            k = kanji_to_int(num)
            if k is None:
                continue
            v = float(k)
        if big == "万":
            v *= 10_000
        elif big == "億":
            v *= 100_000_000
        out.setdefault(unit, set()).add(v)
    return out


NEG_NORMS = {"ない", "無い", "ず", "ぬ", "ん"}
NEG_WORDS = ("否定", "なかった", "ません", "見送", "否認")
# 形は否定でも意味は否定ではない言い回し（食い違いの誤検出を防ぐ）
NOT_NEG = ("否めない", "ざるを得ない", "ざるをえない", "かもしれない", "に違いない", "しかない", "ほかない", "欠かせない", "かねない")


def _strip_quotes(text: str) -> str:
    return re.sub(r"「[^」]*」", "「」", text)


def has_final_negation(text: str) -> bool:
    t = _strip_quotes(normalize(text)).rstrip("。．.！!？?")
    tail = t[-14:]
    for w in NOT_NEG:
        tail = tail.replace(w, "")
    if any(w in tail for w in NEG_WORDS):
        return True
    toks = tokenize(tail)
    return any(tk.pos[0] in ("助動詞", "形容詞") and tk.norm in NEG_NORMS for tk in toks[-5:])


def _names_overlap(a: set[str], b: set[str]) -> bool:
    return any(x in y or y in x for x in a for y in b)


def check_pair(t1: str, t2: str) -> tuple[str, Optional[dict]]:
    """('ok' | 'conflict' | 'unlink', 詳細)"""
    # 固有名詞
    p1, p2 = proper_nouns(t1), proper_nouns(t2)
    # 地名は「兵庫県」と「神戸市」のように粒度違いで同じ場所を指すことが多いので、人名だけで判定する
    for kind in ("人名",):
        a = {s for s, k in p1 if k == kind}
        b = {s for s, k in p2 if k == kind}
        if a and b and not _names_overlap(a, b):
            return "unlink", {"type": "proper_noun", "kind": kind, "a": sorted(a), "b": sorted(b)}
    # 数値
    n1, n2 = numbers(t1), numbers(t2)
    diffs = []
    for unit in set(n1) & set(n2):
        if not (n1[unit] & n2[unit]):
            diffs.append({"unit": unit, "a": sorted(n1[unit]), "b": sorted(n2[unit])})
    if diffs:
        return "conflict", {"type": "number", "diffs": diffs}
    # 否定
    g1, g2 = has_final_negation(t1), has_final_negation(t2)
    if g1 != g2:
        return "conflict", {"type": "negation", "a": g1, "b": g2}
    return "ok", None
