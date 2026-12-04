"""パイプライン A（コア / スカートの切り分け）のテスト。架空の文だけを使う。"""
import json

from mumei.analyze import analyze_articles
from mumei.demo_data import sample_articles
from mumei.models import Chunk
from mumei.pipeline.embed import CharNgramEmbedder
from mumei.pipeline.guards import check_pair, has_final_negation, kanji_to_int, numbers
from mumei.pipeline.ingest import build_articles, merge_chunks
from mumei.pipeline.segment import split_sentences
from mumei.pipeline.syndication import assign_voices


def test_split_keeps_quotes():
    s = split_sentences("男性は「怖かった。もう嫌だ」と話した。町は避難指示を出した。")
    assert s == ["男性は「怖かった。もう嫌だ」と話した。", "町は避難指示を出した。"]


def test_merge_chunks_overlap():
    a = "兵庫県見浦町で5日未明、記録的な大雨により"
    b = "記録的な大雨により見浦川が氾濫した。"
    assert merge_chunks([b, a]) == "兵庫県見浦町で5日未明、記録的な大雨により見浦川が氾濫した。"


def test_build_articles_groups_by_url():
    cs = [
        Chunk("前半の文です。", "見出し", None, "A紙", "https://e.com/1", "h1", 0.9),
        Chunk("後半の文です。", "見出し", None, "A紙", "https://e.com/1", "h1", 0.5),
        Chunk("別の記事です。", "別", None, "B紙", "https://e.com/2", "h2", 0.7),
    ]
    arts = build_articles(cs)
    assert len(arts) == 2
    assert max(a.score for a in arts if a.hid == "h1") == 0.9


def test_syndication_merges_voice():
    arts = sample_articles()
    pairs = assign_voices(arts)
    vid = {a.aid: a.vid for a in arts}
    assert vid["demo_kyodo"] == vid["demo_kyoto"]
    assert vid["demo_kobe"] != vid["demo_kyodo"]
    assert pairs


def test_numbers_and_conflict():
    assert numbers("3人が死亡し、約2000世帯に避難指示")["人"] == {3.0}
    assert numbers("三人が死亡")["人"] == {3.0}
    assert kanji_to_int("二十三") == 23
    verdict, info = check_pair("町内で3人が死亡した。", "町内では4人が死亡した。")
    assert verdict == "conflict" and info["type"] == "number"
    assert check_pair("町内で3人が死亡した。", "3人が死亡した。")[0] == "ok"


def test_negation():
    assert has_final_negation("人的被害は確認されていない。")
    assert not has_final_negation("人的被害が確認された。")
    assert not has_final_negation("男性は「逃げる時間がなかった」と話した。")


def test_end_to_end_core_and_skirt():
    r = analyze_articles(sample_articles(), embedder=CharNgramEmbedder())
    facts = r["facts"]
    core = [f for f in facts if f["cls"] == "core"]
    assert core, "コアが 1 つもない"
    # 氾濫の事実は 5 つの独立した情報源すべてが触れている
    assert any(f["support"] == 5 and "氾濫" in f["label"] for f in core)
    # 死者数の食い違い（3人 / 4人）を検出する
    assert any(c["type"] == "number" for f in facts for c in f["conflicts"])
    # 産経の論説の主張はスカート
    sankei = [f for f in facts if f["names"] == ["産経新聞"]]
    assert sankei and all(f["cls"].startswith("skirt") for f in sankei)
    # 転載は 1 つの情報源として数える
    assert r["meta"]["n_voices"] == 5


def test_output_has_no_article_body():
    """GaranAI の取得結果をそのまま出力しない: 本文の文が出力 JSON に含まれていないこと。"""
    arts = sample_articles()
    r = analyze_articles(arts, embedder=CharNgramEmbedder())
    dumped = json.dumps(r, ensure_ascii=False)
    for a in arts:
        for s in split_sentences(a.body):
            assert s not in dumped


def test_merge_chunks_drops_near_duplicates():
    a = "昨年11月の首相の答弁を機に、中国は政権の安保政策に強く反発を続けている。"
    b = "中国は、昨年11月の首相の答弁を機に、政権の安保政策に強く反発を続けている。"
    assert merge_chunks([a, b]) == a


def test_coherence_warnings_for_mixed_events():
    from mumei.models import Article

    arts = [
        Article("x1", "h1", "A紙", "u1", "大雨で川が氾濫", "2021-09-18T00:00:00Z", "見浦町で大雨により川が氾濫した。町は避難指示を出した。"),
        Article("x2", "h2", "B紙", "u2", "減税法案を可決", "2026-11-06T00:00:00Z", "衆院本会議で減税法案が可決された。野党は反対した。"),
    ]
    r = analyze_articles(arts, embedder=CharNgramEmbedder())
    assert any("掲載日" in w for w in r["warnings"])
    assert any("共通の事実" in w for w in r["warnings"])
    assert analyze_articles(sample_articles(), embedder=CharNgramEmbedder())["warnings"] == []
