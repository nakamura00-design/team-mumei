"""shell（画面の側）形式への変換のテスト。架空データのみ。"""
import json

from fastapi.testclient import TestClient

from mumei.analyze import analyze_articles
from mumei.api import app
from mumei.demo_data import sample_articles
from mumei.pipeline.embed import CharNgramEmbedder
from mumei.pipeline.segment import split_sentences
from mumei.shell_adapter import period_to_range, to_shell


def _shell():
    res = analyze_articles(sample_articles(), embedder=CharNgramEmbedder())
    return to_shell(res, "見浦川の氾濫", {"from": "2026-07-04", "to": "2026-07-06"}, max_outlets=6)


def test_shell_shape():
    d = _shell()
    for k in ("query", "period", "fetchedAt", "event", "oneLine", "coreFacts", "topicSummary", "outlets", "topics"):
        assert k in d
    ids = {o["id"] for o in d["outlets"]}
    assert len(d["outlets"]) == 6
    assert all(o["focus"] and o["summary"] and o["articles"] for o in d["outlets"])
    numbers = [a["number"] for o in d["outlets"] for a in o["articles"]]
    assert numbers == list(range(1, len(numbers) + 1))  # 根拠番号は全社で通し番号
    for t in d["topics"]:
        assert set(t["notes"]) <= ids
        for n in t["notes"].values():
            assert set(n["evidence"]) <= set(numbers)
    assert any("食い違い" in f for f in d["coreFacts"])


def test_shell_has_no_article_body():
    d = _shell()
    dumped = json.dumps(d, ensure_ascii=False)
    for a in sample_articles():
        for s in split_sentences(a.body):
            assert s not in dumped


def test_period_to_range():
    assert period_to_range({"from": "2026-11-04", "to": "2026-12-04"}) == (
        "2026-11-04T00:00:00+09:00", "2026-12-05T00:00:00+09:00")
    assert period_to_range(None) == (None, None)


def test_routes():
    c = TestClient(app)
    html = c.get("/").text
    assert 'id="news-data"' in html and "/bridge.js" in html
    assert c.get("/assets/app.js").status_code == 200
    assert c.get("/bridge.js").status_code == 200
    assert c.get("/api/compare?demo=1&outlets=4").json()["outlets"].__len__() == 4
    assert c.get("/api/compare").status_code == 400
