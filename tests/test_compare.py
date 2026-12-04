from news_compare.compare import build_compare_prompt, group_by_source, parse_llm_json
from news_compare.garanai import Chunk, MockGaranAIClient, parse_chunks


def make_chunk(source: str, score: float, title: str = "t") -> Chunk:
    return Chunk(score, 0, "本文", title, "2026-12-01T00:00:00+09:00", source, "", "h")


def test_group_keeps_top_per_source_and_orders_by_best_score():
    chunks = [
        make_chunk("A", 0.5, "a1"),
        make_chunk("B", 0.9, "b1"),
        make_chunk("A", 0.8, "a2"),
        make_chunk("A", 0.1, "a3"),
        make_chunk("C", 0.2, "c1"),
    ]
    grouped = group_by_source(chunks, per_source=2, max_sources=2)
    assert list(grouped) == ["B", "A"]
    assert [i.chunk.title for i in grouped["A"]] == ["a2", "a1"]
    assert [i.number for items in grouped.values() for i in items] == [1, 2, 3]


def test_parse_chunks_handles_nulls():
    payload = {"r": [{"s": 0.7, "pos": 1, "fld": {"b": None, "t": "x", "pub": None, "src": None, "hid": None, "p": []}}]}
    (c,) = parse_chunks(payload)
    assert c.body == "" and c.source_name == "（出典名なし）" and c.title == "x"


def test_parse_llm_json_strips_fences_and_rejects_garbage():
    assert parse_llm_json('```json\n{"common": ["x"]}\n```') == {"common": ["x"]}
    assert parse_llm_json("説明だけ") is None


def test_prompt_contains_numbers_and_sources():
    grouped = group_by_source(MockGaranAIClient().search("物価"), per_source=1, max_sources=3)
    prompt = build_compare_prompt("物価", grouped)
    assert "[1]" in prompt and "=== サンプル通信 ===" in prompt
