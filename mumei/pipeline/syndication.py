"""② 共同配信などの転載を検出し、独立した情報源 ID (vid) を振る。

言い換えではなく「転載」を見つけたいので、埋め込みではなく文字 n-gram の包含率で判定する。
"""
from __future__ import annotations

from ..models import Article
from ..nlp import normalize

N = 5
THRESHOLD = 0.8


def _grams(text: str, n: int = N) -> set[str]:
    t = normalize(text).replace(" ", "")
    return {t[i : i + n] for i in range(max(0, len(t) - n + 1))}


def containment(a: str, b: str, n: int = N) -> float:
    ga, gb = _grams(a, n), _grams(b, n)
    if not ga or not gb:
        return 0.0
    return len(ga & gb) / min(len(ga), len(gb))


def assign_voices(articles: list[Article], threshold: float = THRESHOLD) -> list[tuple[str, str, float]]:
    """articles[*].vid を埋める。転載と判定した (aid, aid, 包含率) の組を返す。"""
    parent = list(range(len(articles)))

    def find(x: int) -> int:
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    pairs = []
    for i in range(len(articles)):
        for j in range(i + 1, len(articles)):
            c = containment(articles[i].body, articles[j].body)
            if c >= threshold:
                parent[find(i)] = find(j)
                pairs.append((articles[i].aid, articles[j].aid, round(c, 3)))
    roots: dict[int, str] = {}
    for i, a in enumerate(articles):
        r = find(i)
        roots.setdefault(r, f"v{len(roots)}")
        a.vid = roots[r]
    return pairs
