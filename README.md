# ニュース比べ読み（チーム無銘）

同じ話題を、各社がどう伝えているかを並べて比べるアプリ。GaranAI API Hackathon（2026-12-04）用。

## 流れ

1. ユーザーの質問を LLM が検索キーワードに変換
2. GaranAI RAG 検索 API で記事の断片を最大100件取得
3. 出典（社）ごとにまとめ、関連度の高い社から数社・各社数件を選ぶ
4. LLM が各社の「焦点」と要約、共通点・違いを JSON で返す（記事にないことは書かない／社の評価はしない）
5. 社ごとのカードに要約・根拠番号・元記事（日付・リンク）を並べて表示

## 動かし方

```
python -m venv .venv
.venv\Scripts\activate        # mac/linux: source .venv/bin/activate
pip install -r requirements.txt
copy .env.example .env        # mac/linux: cp .env.example .env  → 値を入れる
streamlit run app.py
```

認証情報がまだ無いときは、サイドバーの「ダミーデータで試す」をオンにし、`.env` で `LLM_PROVIDER=mock` にすると画面だけ確認できる。

テスト: `pytest`

## ファイル

- `app.py` 画面（Streamlit）
- `news_compare/garanai.py` GaranAI API（トークン取得・検索）とダミー
- `news_compare/compare.py` 社ごとのまとめ・プロンプト・JSON 読み取り
- `news_compare/llm.py` LLM の切り替え（Anthropic / OpenAI 互換 / ダミー）

## データの扱い

- 取得データは保存しない（画面表示のみ）。商用利用・再配布はしない。
- 画面に GaranAI と各記事の出典を表示する。
