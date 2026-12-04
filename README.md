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
- `make_podcast.py` ポッドキャストを作るコマンド
- `news_podcast/script.py` 記事（コア・差分）の読み込みと、ひとり語りの台本づくり
- `news_podcast/tts.py` Gemini TTS で台本を音声にし、mp3 にする

## ニュースのポッドキャスト（ひとり語り）

同じ出来事を報じた数紙の記事から、ひとりの読み手が読み上げるポッドキャスト（mp3）を作る。

- 多くの新聞に共通する内容（**コア**）は、出典を付けずに出来事の骨格として読む
- 1〜2紙だけが伝える内容（**差分**）は、必ず「A新聞によると」のように出典を添えて読む。新聞によって数字が違うときは、違うまま伝える
- 台本は LLM への1回の呼び出しで書く（LLM は上と同じ `LLM_PROVIDER` で切り替わる）。音声合成は Gemini TTS

```
python make_podcast.py samples/sample_event.json              # 台本 → mp3
python make_podcast.py samples/sample_event.json --no-audio   # 台本だけ（まず中身を確認したいとき）
python make_podcast.py samples/sample_event.json --rewrite    # 台本を書き直す
python make_podcast.py samples/sample_event.csv --chars 1200  # 長さの目安（約300字で1分。既定1500字）
```

出力は `podcast_out/<入力ファイル名>/` に `script.txt` と mp3。`script.txt` は手で直してよく、次の実行ではその台本のまま音声にする。mp3 にするには ffmpeg が要る（無ければ wav で保存）。`.env` に `GEMINI_API_KEY` が必要。

### 入力の形式

JSON（`samples/sample_event.json`）。`core` と `diffs` は省略でき、省略すると LLM が記事を読み比べてコアと差分を見分ける。

```json
{
  "title": "出来事の名前（任意）",
  "articles": [{"source": "A新聞", "text": "記事本文"}],
  "core": ["各紙に共通する内容"],
  "diffs": [{"text": "一部の新聞だけが伝える内容", "sources": ["A新聞", "B新聞"]}]
}
```

CSV（`samples/sample_event.csv`）。列は `type, source, text`。`type` は `article` / `core` / `diff` / `title`。差分の出典が複数なら `A新聞|B新聞`。`type` 列が無ければ全行を記事として扱う。

サンプルの記事・新聞名・自治体は架空。

## データの扱い

- 取得データは保存しない（画面表示のみ）。商用利用・再配布はしない。
- 画面に GaranAI と各記事の出典を表示する。
