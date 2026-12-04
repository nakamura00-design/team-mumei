"""社ごとの視点カードと、社どうしの比較文（テンプレート生成）。

比較文は、記事本文ではなく自分たちで算出した特徴量から組み立てる。
（GaranAI の取得結果をそのまま・要約して出力しないための設計）
"""
from __future__ import annotations

from collections import Counter, defaultdict

from ..models import Article, FactUnit
from . import dicts
from .frames import SentenceFeatures, top_frames

# フレーミングを集計する対象（差分＝その情報源だけが書いた文）。
# 「部分的に共有」は複数社に共通する内容なので含めない
DIFF_CLASSES = {"skirt", "skirt_candidate"}


def build_cards(
    articles: list[Article],
    fus: list[FactUnit],
    feats: dict[int, SentenceFeatures],
    salience: dict[str, dict],
) -> list[dict]:
    fu_by_id = {fu.fid: fu for fu in fus}
    cls_of_sid = {m: fu.cls for fu in fus for m in fu.members}
    core_fids = {fu.fid for fu in fus if fu.cls == "core"}

    per_article: dict[str, list[SentenceFeatures]] = defaultdict(list)
    for f in feats.values():
        per_article[f.aid].append(f)

    cards = []
    for a in articles:
        fs = per_article.get(a.aid, [])
        diff = [f for f in fs if cls_of_sid.get(f.sid) in DIFF_CLASSES]
        frame_agg: dict[str, float] = defaultdict(float)
        frame_ev: dict[str, Counter] = defaultdict(Counter)
        for f in diff:
            for n, v in f.frames.items():
                frame_agg[n] += v
                frame_ev[n].update(w for w in f.frame_evidence.get(n, []) if not w.startswith("+"))
        src_cnt = Counter(s.category for f in diff for s in f.sources)
        stance_cnt = Counter(s.stance for f in diff for s in f.sources)
        speakers = [s.speaker for f in diff for s in f.sources][:6]
        loc_tags = Counter(f.locality.tag for f in diff if f.locality.tag)
        loc_ev = sorted({e for f in diff for e in f.locality.evidence})
        mod_cnt = Counter(f.modality.category for f in diff)
        n_op = sum(1 for f in diff if f.modality.opinion)

        sal = salience.get(a.aid, {})
        title_fid = sal.get("title_fid")
        covered_core = {fu.fid for fu in fus if a.aid in fu.aids and fu.fid in core_fids}
        meta = dicts.holders().get(a.hid, {})

        cards.append(
            {
                "aid": a.aid,
                "name": dicts.holder_name(a.hid, a.source),
                "kind": meta.get("kind", "other"),
                "region": meta.get("region", ["全国"]),
                "url": a.url,
                "title": a.title,
                "opinion_article": _opinion_title(a.title),
                "counts": {
                    "core": len(covered_core),
                    "core_total": len(core_fids),
                    "partial": sum(1 for fu in fus if fu.cls == "partial" and a.aid in fu.aids),
                    "skirt": sum(1 for fu in fus if fu.cls in ("skirt", "skirt_candidate") and a.aid in fu.aids),
                },
                "modality": dict(mod_cnt),
                "opinion_ratio": round(n_op / len(diff), 3) if diff else 0.0,
                "sources": dict(src_cnt),
                "stances": dict(stance_cnt),
                "speakers": speakers,
                "locality": {"tags": dict(loc_tags), "evidence": loc_ev},
                "frames": [
                    {"name": n, "share": s, "evidence": [w for w, _ in frame_ev[n].most_common(4)]}
                    for n, s in top_frames(frame_agg)
                ],
                "emphasis": {
                    "title_fid": title_fid,
                    "title_is_core": title_fid in core_fids if title_fid is not None else None,
                    "title_cls": fu_by_id[title_fid].cls if title_fid is not None else None,
                    "title_label": fu_by_id[title_fid].label[:4] if title_fid is not None else [],
                    "lead_fids": sal.get("lead_fids", []),
                    "topic_share": sal.get("topic_share", {}),
                },
            }
        )
    for c in cards:
        c["summary"] = summarize(c)
    return cards


def _opinion_title(title: str):
    from .frames import opinion_title

    return opinion_title(title)


def summarize(c: dict) -> str:
    # (連用形, 終止形) の組で持ち、最後の句だけ終止形にする
    parts: list[tuple[str, str]] = []
    if c["opinion_article"]:
        parts.append(("論説記事として意見を明示し", "論説記事として意見を明示している"))
    if c["sources"]:
        cat, n = Counter(c["sources"]).most_common(1)[0]
        parts.append((f"独自部分では{cat}の声を中心に引用し（{n}件）", f"独自部分では{cat}の声を中心に引用している（{n}件）"))
    if c["locality"]["tags"]:
        tag = Counter(c["locality"]["tags"]).most_common(1)[0][0]
        if tag == "地元への波及":
            parts.append(("自社の地域への影響に触れ", "自社の地域への影響に触れている"))
        else:
            parts.append(("現地に密着した情報を加え", "現地に密着した情報を加えている"))
    if c["frames"]:
        f = c["frames"][0]["name"]
        parts.append((f"「{f}」の枠組みが最も強く", f"「{f}」の枠組みが最も強い"))
    em = c["emphasis"]
    if em["title_label"]:
        lab = "・".join(em["title_label"][:3])
        kind = {"core": "共通の事実", "partial": "一部の社と共通の論点"}.get(em["title_cls"], "独自の論点")
        parts.append((f"見出しでは{kind}（{lab}）を前に出し", f"見出しでは{kind}（{lab}）を前に出している"))
    if not parts:
        return f"{c['name']}は、共通の事実を中心に伝えている。"
    body = "、".join(p[0] for p in parts[:-1])
    return f"{c['name']}は、" + (body + "、" if body else "") + parts[-1][1] + "。"


def build_contrasts(cards: list[dict]) -> list[str]:
    """社どうしの違いを、特徴量の比較からテンプレート文で書く。"""
    out = []
    by_frame: dict[str, list[str]] = defaultdict(list)
    for c in cards:
        if c["frames"]:
            by_frame[c["frames"][0]["name"]].append(c["name"])
    if len(by_frame) >= 2:
        segs = [f"{'・'.join(ns)}は「{f}」" for f, ns in by_frame.items()]
        out.append("主な枠組みは社によって分かれる: " + "、".join(segs) + "。")
    voiced = {c["name"]: Counter(c["sources"]).most_common(1)[0][0] for c in cards if c["sources"]}
    if len(set(voiced.values())) >= 2:
        segs = [f"{n}は{cat}" for n, cat in voiced.items()]
        out.append("独自部分で声を拾っている相手が違う: " + "、".join(segs) + "。")
    local = [c["name"] for c in cards if c["locality"]["tags"]]
    if local:
        out.append(f"{'・'.join(local)}は、自社の地域から見た影響を加えている。")
    most = max(cards, key=lambda c: c["counts"]["skirt"], default=None)
    if most and most["counts"]["skirt"] > 0:
        out.append(f"独自の事実・視点を最も多く含むのは{most['name']}（{most['counts']['skirt']}件）。")
    return out
