"""各社のニュースの伝え方を比べるアプリ（GaranAI API Hackathon / チーム無銘）

起動: streamlit run app.py
"""

from __future__ import annotations

import os

import streamlit as st
from dotenv import load_dotenv

from news_compare.compare import compare, group_by_source, rewrite_query
from news_compare.garanai import GaranAIClient, GaranAIError, MockGaranAIClient
from news_compare.llm import LLMError, make_llm

load_dotenv()

SORT_LABELS = {"関連度順": "rel", "新しい順": "pd", "古い順": "pa"}

st.set_page_config(page_title="ニュース比べ読み", layout="wide")
st.title("ニュース比べ読み")
st.caption("同じ話題を、各社がどう伝えているかを並べて比べます。評価はせず、焦点の違いだけを示します。")

with st.sidebar:
    st.header("設定")
    use_mock_api = st.toggle("ダミーデータで試す（API未接続）", value=os.getenv("GARANAI_MOCK") == "1")
    use_rewrite = st.toggle("質問を検索キーワードに変換する", value=True)
    sort_label = st.selectbox("並び順", list(SORT_LABELS))
    max_sources = st.slider("比べる社の数", 2, 8, 4)
    per_source = st.slider("1社あたりの記事数", 1, 5, 3)


def get_client():
    if use_mock_api:
        return MockGaranAIClient()
    return GaranAIClient(
        client_id=os.getenv("GARANAI_CLIENT_ID", ""),
        client_secret=os.getenv("GARANAI_CLIENT_SECRET", ""),
        api_base=os.getenv("GARANAI_API_BASE", ""),
    )


def render_outlet(card: dict | None, items) -> None:
    if card:
        st.markdown(f"**焦点：{card.get('focus', '')}**")
        st.write(card.get("summary", ""))
        ev = card.get("evidence") or []
        if ev:
            st.caption("根拠: " + " ".join(f"[{n}]" for n in ev))
    else:
        st.info("この社の要約はありません（記事不足、またはLLMが比較対象にしませんでした）")
    with st.expander("元の記事"):
        for item in items:
            c = item.chunk
            link = f"[{c.title or '（無題）'}]({c.source_url})" if c.source_url else (c.title or "（無題）")
            st.markdown(f"[{item.number}] {link}  \n{c.published[:10]}")
            st.caption(c.body[:300])


question = st.text_input("調べたい話題", placeholder="例：最低賃金の引き上げについて各社はどう伝えている？")

if st.button("比べる", type="primary", disabled=not question.strip()):
    try:
        llm = make_llm()
        client = get_client()
        with st.spinner("検索キーワードを作っています…"):
            query = rewrite_query(llm, question) if use_rewrite else question
        st.write(f"検索キーワード：`{query}`")

        with st.spinner("記事を検索しています…"):
            chunks = client.search(query, limit=100, sort=SORT_LABELS[sort_label])
        if not chunks:
            st.warning("記事が見つかりませんでした。キーワードを変えて試してください。")
            st.stop()

        grouped = group_by_source(chunks, per_source=per_source, max_sources=max_sources)
        st.write(f"{len(chunks)}件の記事断片から、{len(grouped)}社を比べます。")

        with st.spinner("各社の伝え方をまとめています…"):
            result, raw = compare(llm, question, grouped)
    except (GaranAIError, LLMError) as exc:
        st.error(str(exc))
        st.stop()
    except Exception as exc:  # noqa: BLE001 - show any failure on stage instead of a stack trace
        st.error(f"予期しないエラー: {exc}")
        st.stop()

    if result is None:
        st.warning("LLMの出力をうまく読み取れなかったので、そのまま表示します。")
        st.write(raw)
        st.stop()

    cards = {c.get("source"): c for c in result.get("outlets", []) if isinstance(c, dict)}
    cols = st.columns(len(grouped))
    for col, (source, items) in zip(cols, grouped.items()):
        with col:
            st.subheader(source)
            render_outlet(cards.get(source), items)

    left, right = st.columns(2)
    with left:
        st.subheader("共通している点")
        for point in result.get("common", []):
            st.markdown(f"- {point}")
    with right:
        st.subheader("違っている点")
        for point in result.get("differences", []):
            st.markdown(f"- {point}")
    if result.get("insufficient"):
        st.caption("記事が足りず比較できなかった社：" + "、".join(result["insufficient"]))

st.divider()
st.caption("データ提供：GaranAI（ソフトバンク株式会社）／各記事の出典は記事ごとに表示。取得データは保存しません。")
