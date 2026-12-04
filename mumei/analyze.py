"""パイプライン全体のまとめ役。

analyze_articles(): 記事のリストを受け取り、コア / スカート / フレーミングの分析結果を返す
analyze_event():    GaranAI を都度検索してから analyze_articles() を呼ぶ（結果は保存しない）

出力には記事本文を含めない（debug=True のときだけ、開発用に文を含める）。
"""
from __future__ import annotations

from datetime import datetime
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


def drop_date_outliers(articles: list[Article]) -> tuple[list[Article], list[str]]:
    """掲載日が他の記事（中央値）から MAX_DAY_SPREAD 日以上離れた記事を比較から外す（3 本以上のときだけ）。"""
    dated = [(a, _parse_dt(a.pub)) for a in articles]
    ds = sorted(d for _, d in dated if d)
    if len(articles) < 3 or len(ds) < 3:
        return articles, []
    median = ds[len(ds) // 2]
    keep, notes = [], []
    for a, d in dated:
        if d and abs((d - median).days) > MAX_DAY_SPREAD:
            notes.append(
                f"{dicts.holder_name(a.hid, a.source)}の記事（{d:%Y-%m-%d}）は、他の記事と掲載日が離れているため比較から外しました。"
            )
        else:
            keep.append(a)
    if len(keep) < 2:
        return articles, []
    return keep, notes


def analyze_articles(articles: list[Article], embedder: Optional[Embedder] = None, debug: bool = False) -> dict:
    emb = embedder or get_embedder()
    articles, dropped = drop_date_outliers(articles)
    synd = assign_voices(articles)
    sents = segment(articles)
    body = [s for s in sents if s.role != "title"]
    E = emb.encode([s.norm for s in sents])

    # ④ 対応付け → ⑤ ガード → ⑥ FU と論点
    acfg = align_mod.AlignConfig(floor_hi=emb.floor_hi, floor_lo=emb.floor_lo, cap=getattr(emb, "cap", 0.06))
    edges, th = align_mod.align(body, E, acfg)
    edges, unlinked = apply_guards(edges, {s.sid: s.text for s in body})
    ucfg = UnitConfig(tau_merge=th["tau_lo"], tau_topic=emb.floor_topic)
    fus, topics = build_units(body, E, edges, ucfg)

    # B. フレーミング（差分の文に対して、ルールと辞書で）
    by_sid = {s.sid: s for s in body}
    core_texts = [by_sid[m].text for fu in fus if fu.cls == "core" for m in fu.members]
    event_prefs = locality.event_regions(core_texts or [s.text for s in body])
    # フレーミングは文全体で判定する（話者と述語が別の節に分かれるため）。
    # 1 文につき代表の節を 1 つ選ぶ: その文の節に独自（スカート）のものがあればそれを代表にする
    cls_of = {m: fu.cls for fu in fus for m in fu.members}
    rep: dict[tuple, int] = {}
    for s in body:
        key = (s.aid, s.pos)
        if key not in rep or (cls_of.get(s.sid, "").startswith("skirt") and not cls_of.get(rep[key], "").startswith("skirt")):
            rep[key] = s.sid
    feats = {sid: frames.featurize(sid, by_sid[sid].aid, by_sid[sid].hid, by_sid[sid].full or by_sid[sid].text, event_prefs)
             for sid in rep.values()}
    sal = salience.compute(articles, sents, fus, E)
    cards = profile.build_cards(articles, fus, feats, sal)
    contrasts = profile.build_contrasts(cards)

    name_of = {a.aid: dicts.holder_name(a.hid, a.source) for a in articles}
    warnings = dropped + check_coherence(articles, fus, edges)
    result = {
        "warnings": warnings,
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
                {"sid": s.sid, "aid": s.aid, "pos": s.pos, "clause": s.clause, "role": s.role, "text": s.text}
                for s in sents
            ],
            "fu_members": {fu.fid: fu.members for fu in fus},
            "edges": [
                {"i": e.i, "j": e.j, "cos": round(e.cos, 3), "kind": e.kind, "conflict": e.conflict} for e in edges
            ],
            "unlinked": unlinked,
        }
    return result


MAX_DAY_SPREAD = 14


def _parse_dt(s: Optional[str]):
    if not s:
        return None
    try:
        return datetime.fromisoformat(s.replace("Z", "+00:00"))
    except ValueError:
        return None


def check_coherence(articles: list[Article], fus, edges) -> list[str]:
    """同じ出来事の記事が集まっているかを確認し、怪しければ警告文を返す。"""
    out = []
    dts = [d for d in (_parse_dt(a.pub) for a in articles) if d]
    if len(dts) >= 2:
        spread = (max(dts) - min(dts)).days
        if spread > MAX_DAY_SPREAD:
            out.append(
                f"記事の掲載日が最大 {spread} 日離れています（{min(dts):%Y-%m-%d}〜{max(dts):%Y-%m-%d}）。"
                "別々の出来事の記事が混ざっている可能性があります。期間（since / until）で絞ってください。"
            )
    if len({a.vid for a in articles}) >= 2 and not any(fu.cls in ("core", "partial") for fu in fus):
        n_strong = sum(1 for e in edges if e.kind == "strong")
        out.append(
            f"共通の事実が見つかりませんでした（強い対応 {n_strong} 件）。"
            "同じ出来事を報じた記事が集まっていない可能性があります。キーワードや期間を見直してください。"
        )
    if len(articles) < 2:
        out.append("比較できる記事が 2 本未満です。")
    return out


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
