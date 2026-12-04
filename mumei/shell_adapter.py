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


# カードに出す言葉は、専門用語（フレーム名・分類名）ではなく普通の言葉にする
FRAME_PLAIN = {
    "責任": "責任の所在",
    "対立": "対立・批判",
    "人間的関心": "人々の声・暮らし",
    "経済的帰結": "経済への影響",
    "道徳・価値": "価値・倫理",
    "地域": "地元への影響",
}
SOURCE_PLAIN = {
    "市民・当事者": "住民・当事者の声",
    "専門家": "専門家の見方",
    "政府・行政": "行政の発表・説明",
    "政治家・政党": "政治家の発言",
    "企業・団体": "企業・団体の声",
    "外国政府・海外": "海外の反応",
    "個人（肩書なし）": "個人の発言",
    "匿名": "関係者の話",
}


def _top(d: dict) -> Optional[tuple[str, int]]:
    return max(d.items(), key=lambda x: x[1]) if d else None


def _focus(card: dict) -> str:
    """カードの大きな見出し。短く、普通の言葉で。"""
    if card["frames"]:
        name = card["frames"][0]["name"]
        f = FRAME_PLAIN.get(name, name)
        if name == "地域" and "現地密着" in card["locality"]["tags"]:
            f = "現地の詳しい情報"
    elif card["sources"]:
        f = SOURCE_PLAIN.get(_top(card["sources"])[0], _top(card["sources"])[0])
    else:
        em = card["emphasis"]
        f = "・".join(em["title_label"][:2]) if em["title_label"] and em.get("title_cls") != "core" else "共通の事実が中心"
    return f"論説｜{f}" if card["opinion_article"] else f


def _summary(card: dict) -> str:
    """カードの説明。短い文を大事な順に（カードでは最初の 2 行だけ見える）。"""
    parts = []
    em = card["emphasis"]
    if em["title_label"]:
        lab = "・".join(em["title_label"][:2])
        kind = {"core": "共通の事実", "partial": "一部の社と共通の論点"}.get(em.get("title_cls"), "独自の論点")
        parts.append(f"見出しは{kind}「{lab}」。")
    top = _top(card["sources"])
    if top:
        parts.append(f"{SOURCE_PLAIN.get(top[0], top[0])}を引用（{top[1]}件）。")
    if card["locality"]["tags"]:
        tag = _top(card["locality"]["tags"])[0]
        parts.append("自社の地域への影響に触れる。" if tag == "地元への波及" else "現地の詳しい情報を加える。")
    if card["opinion_ratio"]:
        parts.append(f"独自部分の{round(card['opinion_ratio'] * 100)}%が意見。")
    c = card["counts"]
    nums = []
    if c["core_total"]:
        nums.append(f"共通の事実 {c['core']}/{c['core_total']}")
    nums.append(f"独自の記述 {c['skirt']}件")
    parts.append("、".join(nums) + "。")
    return "".join(parts)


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
