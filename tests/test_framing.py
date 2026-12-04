"""フレーミング B（ルール・辞書）のテスト。架空の文だけを使う。"""
from mumei.analyze import analyze_articles
from mumei.demo_data import KOBE, KYODO, TOKUSHIMA, sample_articles
from mumei.framing import attribution, locality, modality
from mumei.framing.frames import featurize
from mumei.pipeline.embed import CharNgramEmbedder


def test_modality_categories():
    assert modality.classify("国は基準を見直すべきだ。").category == "当為・提言"
    assert modality.classify("自治体の責任が問われる。").category == "評価"
    assert modality.classify("被害はさらに広がる恐れがある。").category == "推量・懸念"
    assert modality.classify("町は避難指示を出した。").category == "断定"


def test_modality_ignores_quotes():
    # 引用の中の「べきだ」は話者の意見なので、新聞社の意見にしない
    r = modality.classify("男性は「町はもっと早く知らせるべきだ」と話した。")
    assert r.category == "断定" and not r.opinion


def test_opinion_article_title():
    assert modality.is_opinion_article("【主張】避難の判断を早めよ")
    assert modality.is_opinion_article("社説　災害対応を問う")
    assert not modality.is_opinion_article("見浦川が氾濫")


def test_attribution_patterns():
    r = attribution.extract("自宅が浸水した会社員男性（67）は「怖かった」と話した。")
    assert r and r[0].category == "市民・当事者"
    r = attribution.extract("県内の運送会社の社長は「影響が心配だ」と懸念を示した。")
    assert r and r[0].category == "企業・団体" and r[0].stance == "対立・異議"
    r = attribution.extract("気象庁によると、線状降水帯が発生した。")
    assert r and r[0].category == "政府・行政"
    r = attribution.extract("「対応が遅い」と住民の女性は批判した。")
    assert r and r[0].category == "市民・当事者" and r[0].stance == "対立・異議"
    r = attribution.extract("政府関係者によると、近く方針を決める。")
    assert r and r[0].category == "匿名"


def test_locality():
    ev = ["兵庫県"]
    assert locality.classify("県内と関西を結ぶ物流に影響が出た。", TOKUSHIMA, ev).tag == "地元への波及"
    assert locality.classify("県内では3市町に災害救助法が適用された。", KOBE, ev).tag == "現地密着"
    assert locality.classify("県内では被害はない。", KYODO, ev).tag is None  # 全国の通信社
    assert "兵庫県" in locality.event_regions(["兵庫県見浦町で大雨", "神戸市でも浸水"])


def test_frames_scoring():
    f = featurize(0, "a", KOBE, "自宅が浸水した会社員男性（67）は「逃げる時間がなかった」と話した。", ["兵庫県"])
    assert "人間的関心" in f.frames
    f = featurize(1, "a", KYODO, "自治体の対応の責任が問われる。", ["兵庫県"])
    assert max(f.frames, key=f.frames.get) == "責任"


def test_cards_and_contrasts():
    r = analyze_articles(sample_articles(), embedder=CharNgramEmbedder())
    cards = {c["name"]: c for c in r["cards"]}
    assert cards["神戸新聞"]["sources"].get("市民・当事者")
    assert cards["産経新聞"]["opinion_article"]
    assert cards["産経新聞"]["frames"][0]["name"] == "責任"
    assert cards["徳島新聞"]["locality"]["tags"].get("地元への波及")
    assert r["contrasts"]
    for c in r["cards"]:
        assert c["summary"].endswith("。")


def test_lexicon_ignores_compound_words():
    # 「元経済産業相」の「経済」は経済的帰結の語として数えない
    f = featurize(0, "a", KYODO, "前首相や元経済産業相らが本会議を退席した。", [])
    assert "経済的帰結" not in f.frames
    f = featurize(1, "a", KYODO, "観光客が減り、地域の経済に打撃となった。", [])
    assert "経済的帰結" in f.frames


def test_boost_needs_lexicon_unless_standalone():
    # 語のない文に「政府・行政＋主張」の加点だけで責任フレームを付けない
    f = featurize(0, "a", KYODO, "台湾海峡への備えが大事だと、前総務相は強調。", [])
    assert "責任" not in f.frames
    # 市民の引用は standalone の加点なので、語がなくても人間的関心が付く
    f = featurize(1, "a", KOBE, "近所の主婦（52）は「信じられない」と話した。", [])
    assert "人間的関心" in f.frames


def test_attribution_more_patterns():
    r = attribution.extract("「交流を積み重ねたい」と、山田氏も重要性を指摘した。")
    assert r and r[0].category == "個人（肩書なし）"
    r = attribution.extract("中国は、首相の答弁を機に、政権の政策に反発を続けている。")
    assert r and r[0].category == "外国政府・海外" and r[0].stance == "対立・異議"
    # 1 文字の語は話者句の末尾だけ（人名の中の「市」を行政と誤らない）
    assert attribution.categorize("高市花子氏") == "個人（肩書なし）"
    assert attribution.categorize("防衛相") == "政府・行政"


def test_attribution_ignores_modifier_verbs():
    # 「指摘する声が出ている」は誰かの発言の引用ではない
    assert attribution.extract("町の避難指示は遅かったとして、対応の遅れを指摘する声が出ている。") == []


def test_generic_word_is_not_responsibility_frame():
    f = featurize(0, "a", KYODO, "少子化対策として現金給付を盛り込んだ。", [])
    assert "責任" not in f.frames
