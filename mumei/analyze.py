"""パイプライン全体のまとめ役。

analyze_articles(): 記事のリストを受け取り、コア / スカート / フレーミングの分析結果を返す
analyze_event():    GaranAI を都度検索してから analyze_articles() を呼ぶ（結果は保存しない）

出力には記事本文を含めない（debug=True のときだけ、開発用に文を含める）。
"""
from __future__ import annotations

from typing import Optional

from .framing import dicts, frames, locality, profile, salience
from .garanai import GaranaiClient
from .models import Article
from .pipeline import align as align_mod
from .pipeline.embed import Embedder, get_embedder
from .pipeline.ingest import build_articles, select_articles
from .pipeline.segment import segment
from .pipeline.syndication import assign_voices
from .pipeline.units import UnitConfig, apply_guards, build_units


def analyze_articles(articles: list[Article], embedder: Optional[Embedder] = None, debug: bool = False) -> dict:
    emb = embedder or get_embedder()
    synd = assign_voices(articles)
    sents = segment(articles)
    body = [s for s in sents if s.role != "title"]
    E = emb.encode([s.norm for s in sents])

    # ④ 対応付け → ⑤ ガード → ⑥ FU と論点
    acfg = align_mod.AlignConfig(floor_hi=emb.floor_hi, floor_lo=emb.floor_lo)
    edges, th = align_mod.align(body, E, acfg)
    edges, unlinked = apply_guards(edges, {s.sid: s.text for s in body})
    ucfg = UnitConfig(tau_merge=th["tau_lo"], tau_topic=emb.floor_topic)
    fus, topics = build_units(body, E, edges, ucfg)

    # B. フレーミング（差分の文に対して、ルールと辞書で）
    by_sid = {s.sid: s for s in body}
    core_texts = [by_sid[m].text for fu in fus if fu.cls == "core" for m in fu.members]
    event_prefs = locality.event_regions(core_texts or [s.text for s in body])
    feats = {s.sid: frames.featurize(s.sid, s.aid, s.hid, s.text, event_prefs) for s in body}
    sal = salience.compute(articles, sents, fus, E)
    cards = profile.build_cards(articles, fus, feats, sal)
    contrasts = profile.build_contrasts(cards)

    name_of = {a.aid: dicts.holder_name(a.hid, a.source) for a in articles}
    result = {
        "meta": {
            "embedder": emb.name,
            "thresholds": th,
            "n_articles": len(articles),
            "n_voices": len({a.vid for a in articles}),
            "event_regions": event_prefs,
            "syndication": [{"a": name_of[x], "b": name_of[y], "containment": c} for x, y, c in synd],
            "unlinked_pairs": len(unlinked),
        },
        "articles": [
            {
                "aid": a.aid,
                "name": name_of[a.aid],
                "source": a.source,
                "url": a.url,
                "title": a.title,
                "pub": a.pub,
                "vid": a.vid,
            }
            for a in articles
        ],
        "topics": [{"tid": t.tid, "label": t.label, "fids": t.fids} for t in topics],
        "facts": [
            {
                "fid": fu.fid,
                "cls": fu.cls,
                "support": fu.support,
                "label": fu.label,
                "topic": fu.topic,
                "aids": fu.aids,
                "names": [name_of[x] for x in fu.aids],
                "conflicts": [
                    {**c, "between": [name_of[x] for x in c["between"]]} for c in fu.conflicts
                ],
            }
            for fu in fus
        ],
        "matrix": _matrix(topics, fus, articles),
        "cards": cards,
        "contrasts": contrasts,
    }
    if debug:
        result["debug"] = {
            "sentences": [
                {"sid": s.sid, "aid": s.aid, "pos": s.pos, "role": s.role, "text": s.text} for s in sents
            ],
            "fu_members": {fu.fid: fu.members for fu in fus},
            "edges": [
                {"i": e.i, "j": e.j, "cos": round(e.cos, 3), "kind": e.kind, "conflict": e.conflict} for e in edges
            ],
            "unlinked": unlinked,
        }
    return result


def _matrix(topics, fus, articles) -> dict:
    """論点 × 記事。セルには、その記事が触れている FU のリスト。"""
    cells: dict[int, dict[str, list[dict]]] = {}
    for t in topics:
        row: dict[str, list[dict]] = {}
        for f in t.fids:
            fu = fus[f]
            for aid in fu.aids:
                row.setdefault(aid, []).append({"fid": fu.fid, "cls": fu.cls})
        cells[t.tid] = row
    return {"rows": [t.tid for t in topics], "cols": [a.aid for a in articles], "cells": cells}


def analyze_event(
    queries: list[str],
    since: Optional[str] = None,
    until: Optional[str] = None,
    client: Optional[GaranaiClient] = None,
    max_articles: int = 6,
    debug: bool = False,
) -> dict:
    """GaranAI をその場で検索して分析する。取得結果は保存しない。"""
    client = client or GaranaiClient()
    chunks = client.collect(queries, since=since, until=until)
    articles = select_articles(build_articles(chunks, purposes={"報道"}), max_articles=max_articles)
    return analyze_articles(articles, debug=debug)
