"""Group search chunks by outlet and ask the LLM to compare how each outlet reports a topic."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass

from .garanai import Chunk
from .llm import LLM

BODY_CHARS_PER_CHUNK = 600

QUERY_SYSTEM = (
    "あなたはニュース記事検索の補助をします。ユーザーの質問を、新聞記事の全文検索に向いた"
    "短い検索キーワード（2〜5語、空白区切り）に変換してください。検索キーワードだけを1行で出力し、"
    "説明は書かないでください。"
)

COMPARE_SYSTEM = """あなたは複数の報道機関の記事を比較する編集アシスタントです。
ルール:
- 渡された【記事】に書かれていることだけを使う。記事にないことは推測で補わない。
- 報道機関に「偏っている」「正しい／誤り」などの評価をしない。何に焦点を当てているかを中立に述べる。
- 情報が足りない報道機関は insufficient に入れる。
- 根拠にした記事の番号を evidence に必ず入れる。
- 出力は次の JSON だけ（前後に文章やコードフェンスを付けない）:
{"outlets":[{"source":"出典名","focus":"焦点を一言で","summary":"2〜3文の要約","evidence":[記事番号]}],
 "common":["各社に共通する点"],
 "differences":["各社で違う点"],
 "insufficient":["記事が足りず比較できなかった出典名"]}"""


@dataclass(frozen=True)
class NumberedChunk:
    number: int
    chunk: Chunk


def group_by_source(
    chunks: list[Chunk], per_source: int = 3, max_sources: int = 5
) -> dict[str, list[NumberedChunk]]:
    """Keep the top `per_source` chunks of each outlet, outlets ordered by their best score.

    Each kept chunk gets a global number (1..N) used for citations.
    """
    best: dict[str, float] = {}
    buckets: dict[str, list[Chunk]] = {}
    for c in chunks:
        buckets.setdefault(c.source_name, []).append(c)
        best[c.source_name] = max(best.get(c.source_name, float("-inf")), c.score)

    ordered = sorted(buckets, key=lambda name: best[name], reverse=True)[:max_sources]
    grouped: dict[str, list[NumberedChunk]] = {}
    number = 1
    for name in ordered:
        top = sorted(buckets[name], key=lambda c: c.score, reverse=True)[:per_source]
        numbered = []
        for c in top:
            numbered.append(NumberedChunk(number, c))
            number += 1
        grouped[name] = numbered
    return grouped


def build_compare_prompt(topic: str, grouped: dict[str, list[NumberedChunk]]) -> str:
    lines = [f"【話題】{topic}", "", "【記事】"]
    for source, items in grouped.items():
        lines.append(f"=== {source} ===")
        for item in items:
            c = item.chunk
            lines.append(f"[{item.number}] {c.title}（{c.published[:10]}）")
            lines.append(c.body[:BODY_CHARS_PER_CHUNK])
        lines.append("")
    return "\n".join(lines)


def parse_llm_json(text: str) -> dict | None:
    """Extract the first JSON object from the LLM reply; None if it can't be parsed."""
    cleaned = re.sub(r"^```(?:json)?|```$", "", text.strip(), flags=re.MULTILINE).strip()
    start, end = cleaned.find("{"), cleaned.rfind("}")
    if start == -1 or end <= start:
        return None
    try:
        data = json.loads(cleaned[start : end + 1])
    except json.JSONDecodeError:
        return None
    return data if isinstance(data, dict) else None


def rewrite_query(llm: LLM, question: str) -> str:
    out = llm.chat(QUERY_SYSTEM, question, max_tokens=100).strip().splitlines()
    return (out[0].strip() if out else "") or question


def compare(llm: LLM, topic: str, grouped: dict[str, list[NumberedChunk]]) -> tuple[dict | None, str]:
    """Returns (parsed_json_or_None, raw_text)."""
    raw = llm.chat(COMPARE_SYSTEM, build_compare_prompt(topic, grouped))
    return parse_llm_json(raw), raw
