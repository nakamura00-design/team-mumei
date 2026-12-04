"""デモ・テスト用の【架空】の記事セット。

GaranAI の記事ではなく、チームで書いた架空の文章（見浦町は実在しない町）。
GaranAI の取得結果は保存禁止なので、テストやデモの固定データには必ずこのような自作データを使う。
"""
from __future__ import annotations

from .models import Article

KYODO = "ylr8ugrii7yvbk838njxnsl8wn"
KYOTO = "ojhyakxx2oes1wxdmtlteg4hbo"
KOBE = "dgyi1chw07lb1xjsp19ncycgu4"
MAINICHI = "ukeshfzi4btjj6nj2s1yxp8ifi"
TOKUSHIMA = "osvc39is2bwkdiuy4orz75d1tl"
SANKEI = "dlcims2wfbuwto96ehnnlj9dbx"

_KYODO_BODY = (
    "兵庫県見浦町で5日未明、記録的な大雨により見浦川が氾濫した。"
    "町内では住宅の浸水が相次ぎ、3人が死亡した。"
    "町は約2000世帯に避難指示を出した。"
    "気象庁によると、線状降水帯が発生し、6時間で300ミリを超える雨が降った。"
    "県は災害救助法の適用を決めた。"
)

SAMPLE_ARTICLES: list[Article] = [
    Article(
        aid="demo_kyodo", hid=KYODO, source="共同通信", url="https://example.com/demo/kyodo",
        title="兵庫・見浦町で川が氾濫、3人死亡", pub="2026-07-05T03:00:00Z", body=_KYODO_BODY,
    ),
    # 共同通信の配信をほぼそのまま掲載し、地元の情報を 1 文足した記事（転載の検出テスト用）
    Article(
        aid="demo_kyoto", hid=KYOTO, source="京都新聞", url="https://example.com/demo/kyoto",
        title="見浦川が氾濫、3人死亡　兵庫", pub="2026-07-05T04:00:00Z",
        body=_KYODO_BODY + "京都府内でも一時、大雨警報が出た。",
    ),
    Article(
        aid="demo_kobe", hid=KOBE, source="神戸新聞NEXT", url="https://example.com/demo/kobe",
        title="見浦町の避難指示、遅れ指摘の声　住民「逃げる時間なかった」", pub="2026-07-05T06:00:00Z",
        body=(
            "兵庫県見浦町で5日未明、記録的な大雨で見浦川が氾濫し、住宅の浸水が相次いだ。"
            "町内では4人が死亡した。"
            "町は約2000世帯に避難指示を出した。"
            "見浦町の避難指示は川の氾濫の後だったとして、対応の遅れを指摘する声が出ている。"
            "自宅が浸水した会社員男性（67）は「逃げる時間がなかった。もっと早く知らせてほしかった」と話した。"
            "県内では見浦町を含む3市町に災害救助法が適用された。"
        ),
    ),
    Article(
        aid="demo_mainichi", hid=MAINICHI, source="毎日新聞社", url="https://example.com/demo/mainichi",
        title="線状降水帯で見浦川氾濫　3人死亡、温暖化で大雨の頻度増", pub="2026-07-05T05:00:00Z",
        body=(
            "兵庫県見浦町で5日未明、記録的な大雨によって見浦川が氾濫した。"
            "住宅の浸水が相次ぎ、町内で3人が死亡した。"
            "町は約2000世帯に避難指示を出した。"
            "気象庁によると、線状降水帯が発生し、6時間で300ミリを超える雨が降った。"
            "防災が専門の東西大の教授は「温暖化で同じ規模の大雨は今後も増える。中小河川の対策が課題だ」と指摘した。"
        ),
    ),
    Article(
        aid="demo_tokushima", hid=TOKUSHIMA, source="徳島新聞", url="https://example.com/demo/tokushima",
        title="兵庫の大雨、県内の物流に影響", pub="2026-07-05T07:00:00Z",
        body=(
            "兵庫県見浦町で5日未明、記録的な大雨で見浦川が氾濫した。"
            "大雨の影響で淡路島を通る高速道路が通行止めとなり、県内と関西を結ぶ物流に影響が出た。"
            "県内の運送会社の社長は「荷物の遅れが続けば、売り上げに響く」と懸念を示した。"
            "県によると、県内では人的被害は確認されていない。"
        ),
    ),
    Article(
        aid="demo_sankei", hid=SANKEI, source="産経新聞社", url="https://example.com/demo/sankei",
        title="【主張】見浦川の氾濫　避難の判断を早めよ", pub="2026-07-06T00:00:00Z",
        body=(
            "兵庫県見浦町で記録的な大雨により見浦川が氾濫し、住宅の浸水が相次いだ。"
            "町の避難指示は川の氾濫の後で、判断の遅れは否めない。"
            "自治体の対応の責任が問われる。"
            "国と自治体は避難指示を出す基準を見直すべきだ。"
        ),
    ),
]


def sample_articles() -> list[Article]:
    """呼び出すたびに新しいコピーを返す（vid の書き換えが他に影響しないように）。"""
    from dataclasses import replace

    return [replace(a) for a in SAMPLE_ARTICLES]
