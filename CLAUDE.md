# team-mumei

GaranAI の RAG 用データ API を使い、同じ出来事を報じた複数の新聞社の記事から
**コア（多くの社に共通する事実）** と **スカート（各社に固有の事実・視点・意見）** を切り分けて見せるサイト。
SB ハッカソン用。設計の詳細は `docs/architecture.md`。

このリポジトリには 2 つの実装がある:
- `news_compare/` + `app.py`: Streamlit の比べ読みアプリ（LLM で各社の焦点をまとめる）
- `mumei/`: 埋め込み（ruri-v3）とルール・辞書でコア / スカート / フレーミングを分析する FastAPI 版（以下の構成はこちら）
- `shell/`: 画面の側（デザイン担当が作成）。**このフォルダのファイルは書き換えない**。
  mumei とは `mumei/shell_adapter.py`（分析結果 → shell のデータ形式）と `mumei/static/bridge.js`（「比べる」→ API → `NewsCompare.render`）でつなぐ。
  `/` は `shell/index.html` に bridge.js の読み込みだけを差し込んで返す。旧画面は `/classic`

## GaranAI の利用ルール（最優先。違反するコードは書かない）

- **そのまま出力しない**（GaranAI の担当者に確認済み: 付加価値のない出力は不可）: RAG の検索結果（本文チャンク）を、そのまま・要約・翻訳・翻案して画面や API 出力に出さない。
  出力は必ず自分たちの分析で加工したもの（論点ラベル、支持数、食い違い、フレーミングの特徴量、テンプレート文）にする。
  記事本文の代わりに、見出しと元記事へのリンクで送客する。
  `tests/test_pipeline.py::test_output_has_no_article_body` がこれを確認しているので、壊さないこと。
- **テンプレートに流してサイトを作らない**: 取得データを並べるだけの画面は作らない。
- **保存しない（蓄積・キャッシュ禁止）**: 検索結果をファイル・DB・メモリキャッシュに保存しない。必要なときに都度 API を叩く。
  メモリ上で再利用してよいのはアクセストークンと、埋め込みモデルの重みだけ。
- **学習しない**: 取得結果でモデルを学習・ファインチューニングしない（分類器の学習も不可）。
  使うのは学習済みモデル・ルール・辞書だけ。しきい値の調整に GaranAI の記事を保存して使わない。
- **テスト・デモのデータ**: GaranAI の記事を固定データにしない。`mumei/demo_data.py` のような自作の架空データを使う。
- **秘密情報**: `client_secret` は `.env` にだけ置く。コード・コミット・ログ・チャットに出さない。
  GaranAI はブラウザから直接呼ばず、必ずサーバー経由（`mumei/api.py`）で呼ぶ。

## 構成

```
mumei/
  garanai.py            GaranAI クライアント（トークンだけメモリで再利用）
  analyze.py            パイプライン全体のまとめ役（出力 JSON を組み立てる）
  pipeline/             A. コア / スカートの切り分け
    ingest.py           ① チャンク → 記事の復元・比較対象の選択
    segment.py          文分割（「」内では切らない）
    syndication.py      ② 共同配信などの転載検出 → vid（独立した情報源 ID）
    embed.py            ③ ruri-v3（本番） / 文字 n-gram（代替）
    align.py            ④ CSLS + 相互最近傍 + 2 段階しきい値
    guards.py           ⑤ 数値・否定・人名のガード → 食い違い
    units.py            ⑥ 制約つきクラスタリング → FU → コア/部分/スカート → 論点
  framing/              B. スカートのフレーミング（ルール・辞書）
    quotes.py           地の文と引用の分離
    modality.py         抽出器1 事実か意見か
    attribution.py      抽出器2 誰に語らせているか
    locality.py         抽出器3 地元の視点
    salience.py         抽出器4 何を強調しているか（全文が対象）
    frames.py           抽出器5 フレームのスコア
    profile.py          社ごとの視点カードと比較文（テンプレート）
    dict/*.yaml         辞書。ルールの調整はまずここを編集する
  shell_adapter.py      分析結果を shell/ のデータ形式（shell/README.md）に変換
  api.py                FastAPI（/ と /api/compare が shell 用、/api/analyze と /classic が旧画面用）
  static/bridge.js      shell と API をつなぐ JS
  static/index.html     旧画面
config/events.yaml      決め打ちで分析する出来事
tests/                  pytest（架空データのみ）
```

## よく使うコマンド

```bash
pip install -r requirements.txt    # 基本（文字 n-gram の代替埋め込みで動く）
pip install sentence-transformers "transformers>=4.48" torch   # ruri-v3 を使う場合
python -m pytest                   # テスト（MUMEI_EMBEDDER=char で走る）
uvicorn mumei.api:app --reload     # http://127.0.0.1:8000
```

環境変数は `.env.example` を参照。`MUMEI_EMBEDDER=char` にするとモデルなしで動く。

## 実装の約束

- ルール・辞書の変更は `mumei/framing/dict/*.yaml` で行い、コードに語を直書きしない。
- 新しいルールを足したら、架空の例文で `tests/` に単体テストを足す。
- しきい値は埋め込みごとに違う（`embed.py` の `floor_hi` / `floor_lo` / `floor_topic`）。ruri-v3 の値は実データで目視確認して調整する。
- 出力 JSON に記事本文を入れない（`debug=True` は開発用で、`/api/demo` でのみ使う）。
