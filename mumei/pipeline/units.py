"""⑥ 事実のまとまり (FU) を作り、コア / 部分的に共有 / スカートを判定し、論点にまとめる。"""
from __future__ import annotations

import math
from collections import Counter, defaultdict
from dataclasses import dataclass, field

import numpy as np

from ..models import Edge, FactUnit, Sentence
from ..nlp import content_words
from .guards import check_pair


@dataclass
class UnitConfig:
    core_ratio: float = 0.6     # 独立情報源のうちこの割合以上（かつ 2 以上）が触れていればコア
    tau_merge: float = 0.78     # クラスタ統合時の平均リンクの下限（通常は tau_lo を入れる）
    tau_topic: float = 0.80     # FU を論点にまとめるときの下限


@dataclass
class Topic:
    tid: int
    fids: list[int]
    label: list[str] = field(default_factory=list)


def apply_guards(edges: list[Edge], text_of: dict[int, str]) -> tuple[list[Edge], list[dict]]:
    kept, removed = [], []
    for e in edges:
        verdict, info = check_pair(text_of[e.i], text_of[e.j])
        if verdict == "unlink":
            removed.append({"i": e.i, "j": e.j, **info})
            continue
        if verdict == "conflict":
            e.conflict = info
        kept.append(e)
    return kept, removed


def cluster(sents: list[Sentence], S: np.ndarray, edges: list[Edge], tau_merge: float) -> list[list[int]]:
    """強い対応を辺に、同じ記事の文は同じクラスタに入れない制約つきで凝集する。"""
    aid_of = {s.sid: s.aid for s in sents}
    cid = {s.sid: s.sid for s in sents}
    members: dict[int, set[int]] = {s.sid: {s.sid} for s in sents}
    arts: dict[int, set[str]] = {s.sid: {s.aid} for s in sents}

    for e in sorted((e for e in edges if e.kind == "strong"), key=lambda e: -e.cos):
        ci, cj = cid[e.i], cid[e.j]
        if ci == cj or arts[ci] & arts[cj]:
            continue
        pairs = [S[a, b] for a in members[ci] for b in members[cj] if aid_of[a] != aid_of[b]]
        if pairs and float(np.mean(pairs)) < tau_merge:
            continue
        # cj を ci に統合
        for m in members[cj]:
            cid[m] = ci
        members[ci] |= members.pop(cj)
        arts[ci] |= arts.pop(cj)
    return [sorted(m) for m in members.values()]


def _label_shared(texts: list[str], k: int = 6) -> list[str]:
    sets = [list(dict.fromkeys(content_words(t, nouns_only=True))) for t in texts]
    cnt = Counter(w for s in sets for w in s)
    order = {w: i for i, w in enumerate(w for s in sets for w in s)}
    shared = [w for w, c in cnt.items() if c >= 2]
    shared.sort(key=lambda w: (-cnt[w], order[w]))
    return shared[:k]


def _label_distinct(text: str, df: Counter, n_docs: int, k: int = 4) -> list[str]:
    nouns = list(dict.fromkeys(content_words(text, nouns_only=True)))
    ws = nouns if nouns else list(dict.fromkeys(content_words(text)))
    ws.sort(key=lambda w: -math.log((n_docs + 1) / (df[w] + 1)))
    return ws[:k]


def build_units(
    sents: list[Sentence],
    E: np.ndarray,
    edges: list[Edge],
    cfg: UnitConfig,
) -> tuple[list[FactUnit], list[Topic]]:
    S = E @ E.T
    text_of = {s.sid: s.text for s in sents}
    by_sid = {s.sid: s for s in sents}
    n_voices = len({s.vid for s in sents})
    core_min = max(2, math.ceil(cfg.core_ratio * n_voices))

    groups = cluster(sents, S, edges, cfg.tau_merge)
    df = Counter(w for s in sents for w in set(content_words(s.text)))

    fus: list[FactUnit] = []
    fid_of: dict[int, int] = {}
    for g in sorted(groups, key=lambda g: (by_sid[g[0]].aid, by_sid[g[0]].pos)):
        vids = sorted({by_sid[m].vid for m in g})
        fu = FactUnit(
            fid=len(fus),
            members=g,
            aids=sorted({by_sid[m].aid for m in g}),
            vids=vids,
            support=len(vids),
        )
        texts = [text_of[m] for m in g]
        fu.label = _label_shared(texts) if len(g) >= 2 else []
        if len(fu.label) < 2:
            fu.label = list(dict.fromkeys(fu.label + _label_distinct(texts[0], df, len(sents))))[:4]
        for m in g:
            fid_of[m] = fu.fid
        fus.append(fu)

    # 食い違いとグレーの対応を FU に付ける
    grey_to_other_voice: set[int] = set()
    for e in edges:
        fi, fj = fid_of.get(e.i), fid_of.get(e.j)
        if fi is None or fj is None:
            continue
        if e.conflict and fi == fj:
            fus[fi].conflicts.append({"between": [by_sid[e.i].aid, by_sid[e.j].aid], **e.conflict})
        if e.kind == "grey" and fi != fj and by_sid[e.i].vid != by_sid[e.j].vid:
            grey_to_other_voice.update((fi, fj))

    for fu in fus:
        if n_voices >= 2 and fu.support >= core_min:
            fu.cls = "core"
        elif fu.support >= 2:
            fu.cls = "partial"
        elif fu.fid in grey_to_other_voice:
            fu.cls = "skirt_candidate"
        else:
            fu.cls = "skirt"

    topics = build_topics(fus, E, cfg.tau_topic, by_sid)
    return fus, topics


def build_topics(fus: list[FactUnit], E: np.ndarray, tau: float, by_sid: dict[int, Sentence]) -> list[Topic]:
    """FU の重心ベクトルを平均リンクで凝集して論点にする。"""
    if not fus:
        return []
    C = np.stack([E[fu.members].mean(axis=0) for fu in fus])
    C /= np.linalg.norm(C, axis=1, keepdims=True) + 1e-9
    sim = C @ C.T
    groups = [[fu.fid] for fu in fus]
    while True:
        best, bi, bj = -1.0, -1, -1
        for i in range(len(groups)):
            for j in range(i + 1, len(groups)):
                v = float(np.mean([sim[a, b] for a in groups[i] for b in groups[j]]))
                if v > best:
                    best, bi, bj = v, i, j
        if bi < 0 or best < tau:
            break
        groups[bi] += groups.pop(bj)

    # c-TF-IDF でラベルを付ける
    # ラベルは名詞を優先（動詞が混ざると「以降・出産・つく」のように読みにくい）
    def words(text: str) -> list[str]:
        ns = content_words(text, nouns_only=True)
        return ns if ns else content_words(text)

    docs = [[w for f in g for m in fus[f].members for w in words(by_sid[m].text)] for g in groups]
    tf = [Counter(d) for d in docs]
    total = Counter(w for d in docs for w in d)
    avg = (sum(len(d) for d in docs) / len(docs)) or 1.0

    def score(g_idx: int, w: str) -> float:
        return tf[g_idx][w] * math.log(1 + avg / total[w])

    def key(g: list[int]):
        return (-max(fus[f].support for f in g), min(min(by_sid[m].pos for m in fus[f].members) for f in g))

    order = sorted(range(len(groups)), key=lambda i: key(groups[i]))
    topics = []
    for new_id, gi in enumerate(order):
        label = sorted(tf[gi], key=lambda w: -score(gi, w))[:3]
        t = Topic(new_id, sorted(groups[gi], key=lambda f: -fus[f].support), label)
        for f in t.fids:
            fus[f].topic = new_id
        topics.append(t)
    return topics
