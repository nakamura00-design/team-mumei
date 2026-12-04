"""mumei の分析結果（analyze_articles の出力）を、shell/（画面の側）のデータ形式に変換する。

shell の形式は shell/README.md の「データの形」を参照。
shell の各欄は本来 LLM の要約を入れる想定だが、ここでは記事本文を使わず、
mumei が算出した特徴量（論点ラベル・支持数・食い違い・フレーミング）とテンプレート文だけで埋める。
shell が知らない情報（警告・食い違いの詳細・視点カードの全項目）は "mumei" キーに入れる（shell は無視する）。
"""
from __future__ import annotations

import hashlib
from datetime import datetime, timedelta, timezone
from typing import Optional

JST = timezone(timedelta(hours=9))
CLS_TAG = {"core": "共通", "partial": "一部共通", "skirt_candidate": "独自・要確認", "skirt": "独自"}
MAX_TOPICS = 12
MAX_CORE_FACTS = 5


def _conflict_text(c: dict) -> str:
    if c.get("type") == "number":
        return "、".join(
            f"{'/'.join(_num(v) for v in d['a'])}{d['unit']}と{'/'.join(_num(v) for v in d['b'])}{d['unit']}"
            for d in c["diffs"]
        )
    return "否定の有無"


def _num(v: float) -> str:
    return str(int(v)) if float(v).is_integer() else str(v)


def _core_facts(facts: list[dict]) -> list[str]:
    core = sorted((f for f in facts if f["cls"] == "core"), key=lambda f: -f["support"])
    out = []
    for f in core[:MAX_CORE_FACTS]:
        s = "・".join(f["label"][:4])
        if f["conflicts"]:
            c = f["conflicts"][0]
            s += f"（社によって食い違い: {_conflict_text(c)}）"
        out.append(s)
    return out


def _focus(card: dict) -> str:
    if card["frames"]:
        return f"「{card['frames'][0]['name']}」の視点"
    em = card["emphasis"]
    if em["title_label"] and em.get("title_cls") not in ("core", None):
        return "・".join(em["title_label"][:2])
    return "共通の事実が中心"


def _summary(card: dict) -> str:
    extra = []
    if card["counts"]["skirt"]:
        extra.append(f"独自の記述 {card['counts']['skirt']} 件")
    if card["counts"]["core_total"]:
        extra.append(f"共通の事実 {card['counts']['core']}/{card['counts']['core_total']} 件に言及")
    if card["opinion_ratio"]:
        extra.append(f"独自部分の意見の割合 {round(card['opinion_ratio'] * 100)}%")
    if card["locality"]["evidence"]:
        extra.append("地元の手がかり: " + "、".join(card["locality"]["evidence"][:3]))
    return card["summary"] + (" " + "／".join(extra) + "。" if extra else "")


def to_shell(
    result: dict,
    query: str,
    period: Optional[dict] = None,
    fetched_at: Optional[datetime] = None,
    max_outlets: int = 6,
) -> dict:
    facts = {f["fid"]: f for f in result["facts"]}
    cards = {c["aid"]: c for c in result["cards"]}
    articles = result["articles"][:max_outlets]
    number = {a["aid"]: i + 1 for i, a in enumerate(articles)}

    outlets = []
    for a in articles:
        c = cards[a["aid"]]
        outlets.append(
            {
                "id": a["aid"],
                "name": c["name"],
                "focus": _focus(c),
                "summary": _summary(c),
                "articles": [
                    {
                        "number": number[a["aid"]],
                        "title": a["title"] or None,
                        "publishedAt": a["pub"],
                        "sourceName": a["source"],
                        "sourceUrl": a["url"] or None,
                    }
                ],
            }
        )

    topics = []
    for t in result["topics"][:MAX_TOPICS]:
        notes = {}
        for aid, cells in result["matrix"]["cells"].get(t["tid"], {}).items():
            if aid not in number:
                continue
            parts = []
            for cell in cells:
                f = facts[cell["fid"]]
                s = "・".join(f["label"][:3]) + f"（{CLS_TAG.get(f['cls'], f['cls'])}）"
                if f["conflicts"] and any(c["type"] == "number" for c in f["conflicts"]):
                    s += "※数字が社によって違う"
                parts.append(s)
            notes[aid] = {"text": " ／ ".join(parts), "evidence": [number[aid]]}
        if notes:
            topics.append({"label": "・".join(t["label"]), "notes": notes})

    contrasts = list(result.get("contrasts") or [])
    n_core = sum(1 for f in result["facts"] if f["cls"] == "core")
    one_line = contrasts[0] if contrasts else None
    if n_core:
        head = f"{len(articles)}社に共通する事実は {n_core} 件。"
        one_line = head + (one_line or "")
    fetched = (fetched_at or datetime.now(JST)).astimezone(JST)

    return {
        "query": query,
        "period": period,
        "fetchedAt": fetched.isoformat(timespec="seconds"),
        "event": {
            "id": "evt-" + hashlib.sha1(f"{query}|{period}".encode()).hexdigest()[:8],
            "title": query,
        },
        "oneLine": one_line,
        "coreFacts": _core_facts(result["facts"]),
        "topicSummary": " ".join(contrasts[1:]) or None,
        "outlets": outlets,
        "topics": topics,
        "mumei": {
            "warnings": result.get("warnings", []),
            "meta": result.get("meta", {}),
            "conflicts": [
                {"label": f["label"][:4], "between": c["between"], "text": _conflict_text(c)}
                for f in result["facts"]
                for c in f["conflicts"]
            ],
            "cards": result.get("cards", []),
        },
    }


def period_to_range(period: Optional[dict]) -> tuple[Optional[str], Optional[str]]:
    """shell の期間 {from, to}（日付）を GaranAI の since / until（until は含まない）に変換する。"""
    if not period or not period.get("from") or not period.get("to"):
        return None, None
    since = f"{period['from']}T00:00:00+09:00"
    to = datetime.fromisoformat(period["to"]) + timedelta(days=1)
    until = f"{to:%Y-%m-%d}T00:00:00+09:00"
    return since, until
