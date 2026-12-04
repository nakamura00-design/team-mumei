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

---

# mumei: コアとスカートの切り分け＋フレーミング分析（FastAPI 版）

`mumei/` は、上の比べ読みアプリとは別の実装です。LLM に要約させず、文の埋め込み（ruri-v3）とルール・辞書で

- **コア**: 多くの社に共通する事実（と、社によって数字などが食い違う事実）
- **スカート**: その社だけが書いた事実・視点・意見
- **フレーミング**: 誰の声を拾ったか、意見か事実か、地元目線か、何を見出しにしたか、どの枠組みで語ったか

を切り分けます。GaranAI の担当者から「RAG の検索結果をそのまま出力するのは不可（自分たちの付加価値が必要）」と確認したため、
記事本文は表示せず、分析結果（論点ラベル・支持数・食い違い・特徴量・テンプレート文）と元記事へのリンクだけを出します。

## 動かし方

```bash
pip install -r requirements.txt
pip install sentence-transformers "transformers>=4.48" torch   # ruri-v3 を使う場合
cp .env.example .env                                           # GaranAI の認証情報を入れる
uvicorn mumei.api:app --reload                                 # http://127.0.0.1:8000
```

画面は `shell/`（デザイン担当の「ニュース比べ読み」の側）をそのまま使っています。
http://127.0.0.1:8000/?demo=1 で GaranAI なしの架空サンプルを確認できます（旧画面は `/classic`）。分析する出来事は `config/events.yaml` に書きます。
モデルなしで試すときは `.env` で `MUMEI_EMBEDDER=char`（文字 n-gram の代替。言い換えには弱い）。

- 設計: `docs/architecture.md`
- 利用ルールと実装の約束: `CLAUDE.md`
