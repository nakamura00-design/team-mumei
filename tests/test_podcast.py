import wave
from pathlib import Path

import pytest

import make_podcast
from news_podcast.script import (
    InputError,
    Script,
    ScriptError,
    build_script_prompt,
    load_event,
    parse_script,
)
from news_podcast.tts import chunk_paragraphs, concat_wavs

SAMPLES = Path(__file__).resolve().parent.parent / "samples"


def test_json_and_csv_samples_load_the_same_event():
    j = load_event(SAMPLES / "sample_event.json")
    c = load_event(SAMPLES / "sample_event.csv")
    assert len(j.articles) == 4 and j.core and j.diffs
    assert j.title == c.title and j.articles == c.articles and j.core == c.core and j.diffs == c.diffs
    assert ("C新聞", "D新聞") in [d.sources for d in j.diffs]


def test_csv_without_type_column_reads_every_row_as_article(tmp_path):
    p = tmp_path / "news.csv"
    p.write_text("source,text\nA新聞,本文その1\nB新聞,本文その2\n", encoding="utf-8")
    event = load_event(p)
    assert [a.source for a in event.articles] == ["A新聞", "B新聞"] and not event.core


def test_diff_without_source_is_rejected(tmp_path):
    p = tmp_path / "news.json"
    p.write_text('{"core": ["x"], "diffs": [{"text": "y"}]}', encoding="utf-8")
    with pytest.raises(InputError):
        load_event(p)


def test_prompt_attaches_sources_to_diffs():
    prompt = build_script_prompt(load_event(SAMPLES / "sample_event.json"), target_chars=1500)
    assert "【コア" in prompt and "【差分" in prompt
    assert "- （C新聞・D新聞）背景に運転手不足がある。" in prompt
    assert "=== A新聞 ===" in prompt and "約5分" in prompt


def test_prompt_without_core_asks_llm_to_separate(tmp_path):
    p = tmp_path / "news.csv"
    p.write_text("source,text\nA新聞,本文\n", encoding="utf-8")
    prompt = build_script_prompt(load_event(p))
    assert "コアと差分の整理はありません" in prompt


def test_parse_script_and_text_roundtrip():
    s = parse_script('```json\n{"title": "T", "paragraphs": ["一段落目。", " ", "二段落目。"]}\n```')
    assert s.paragraphs == ["一段落目。", "二段落目。"]
    assert Script.from_text(s.to_text()) == s
    with pytest.raises(ScriptError):
        parse_script('{"title": "T", "paragraphs": []}')


def test_chunks_never_split_a_paragraph():
    paras = ["あ" * 1000, "い" * 1000, "う" * 1000, "え" * 3000]
    chunks = chunk_paragraphs(paras, max_chars=2400)
    assert chunks == [paras[:2], [paras[2]], [paras[3]]]


def test_concat_wavs_inserts_silence(tmp_path):
    paths = []
    for i in range(2):
        path = tmp_path / f"{i}.wav"
        with wave.open(str(path), "wb") as w:
            w.setnchannels(1)
            w.setsampwidth(2)
            w.setframerate(24000)
            w.writeframes(b"\x01\x00" * 24000)          # 1秒
        paths.append(path)
    out = tmp_path / "out.wav"
    concat_wavs(paths, out, gap_sec=0.5)
    with wave.open(str(out), "rb") as w:
        assert w.getnframes() == 24000 * 2 + 12000


def test_cli_writes_script_with_mock_llm(tmp_path, monkeypatch):
    monkeypatch.setenv("LLM_PROVIDER", "mock")
    code = make_podcast.main([str(SAMPLES / "sample_event.json"), "--out", str(tmp_path), "--no-audio"])
    script = (tmp_path / "sample_event" / "script.txt").read_text(encoding="utf-8")
    assert code == 0 and script.startswith("（ダミー）今日のニュース")
