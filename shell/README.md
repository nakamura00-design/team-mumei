# ニュース比べ読み：画面の側（シェル）

画面のつくりとデザインだけが入った「側」です。中身（見出し・論点・各社・記事）は入っていません。
システム側が HTML の中に JSON を入れると、その中身で画面ができます。

今は PC 幅（1000px 前後）向けに確認しています。スマホ幅は CSS に最低限の切り替えがあるだけで、まだ確認していません。

## ファイル

| ファイル | 内容 |
|---|---|
| `index.html` | 渡す側の本体。データ欄（`#news-data`）は空 |
| `assets/style.css` | 色・文字・部品のスタイル |
| `assets/app.js` | JSON を読んで画面を組み立てる |
| `examples/minimum-wage.html` | 見本：最低賃金（4社・ダミー） |
| `examples/heavy-snow.html` | 見本：大雪（6社・ダミー）。中身の差し替えの確認用 |
| `examples/data/*.json` | 見本のデータ |
| `tools/build_examples.py` | `examples/data/*.json` から見本の HTML を作り直す |

## 見本の見方

`examples/minimum-wage.html` をブラウザで開く（ダブルクリックで可）。
JSON を直したら、shell フォルダで次を実行して見本を作り直す。

```
python -I tools/build_examples.py
```

## データの渡し方

### 1. HTML に埋め込む（基本）

`index.html` の次の欄に JSON を入れる。

```html
<script type="application/json" id="news-data"> ここに JSON </script>
```

- 空のままなら初期画面（入力の案内）になる
- JSON の形が壊れていたらエラー画面になる
- JSON の中の `</` は `<\/` に置き換えて入れる（script タグが途中で閉じないように）。Python なら `json.dumps(data, ensure_ascii=False).replace("</", "<\\/")`

### 2. JS から渡す

```js
NewsCompare.render(data);          // 結果を表示
NewsCompare.showLoading("記事を検索しています…");
NewsCompare.showEmpty();           // 記事が見つからなかったとき
NewsCompare.showError("混み合っています。もう一度試してください。");
NewsCompare.showInitial();         // 初期画面

// 「比べる」が押されたときに呼ばれる（入力チェック済みの値が来る）
NewsCompare.onSearch = ({ query, period, outlets }) => {
  // query: 文字列（1〜500文字）
  // period: { from: "YYYY-MM-DD", to: "YYYY-MM-DD" }
  // outlets: 2〜6（比べる社の数）
};
```

`onSearch` を設定していないと、「検索システムにまだつながっていません」と表示する。

## データの形

```jsonc
{
  "query": "最低賃金の引き上げ",                 // 入力された出来事。フォームに入る
  "period": { "from": "2026-11-04", "to": "2026-12-04" },  // 指定した期間（日付の帯の両端にもなる）
  "fetchedAt": "2026-12-04T15:30:00+09:00",       // 取得した時刻（「◯時点」「◯時間前」に使う。null 可）

  "event": { "id": "evt-0001", "title": "中立な見出し" },
  "oneLine": "ひとことで言うと（1〜2文）",          // null 可
  "coreFacts": ["共通の事実1", "共通の事実2"],       // 空配列可。「／」区切りで1行に出る
  "topicSummary": "論点の違いを2〜3文で",           // 表の上に出る。null 可

  "outlets": [                                     // 表示する順。色はこの順で自動
    {
      "id": "A",                                   // 社のID（topics の notes で使う）
      "name": "A社",
      "color": "#0072B2",                          // 省略可（省略すると順番で決まる）
      "focus": "企業の負担",                        // 一言の焦点
      "summary": "2〜3文の要約",
      "articles": [
        {
          "number": 1,                             // 根拠番号 [1]（全社で通し番号）
          "title": "記事タイトル",                   // null 可 →「（無題）」
          "publishedAt": "2026-11-20T08:00:00+09:00", // null 可 → 日付を出さない・帯に載せない
          "sourceName": "A新聞",                    // null 可。1社に複数の出典名がありうる
          "sourceUrl": "https://…"                 // null 可 → リンクなし（http/https 以外は無視）
        }
      ]
    }
  ],

  "topics": [                                      // 論点の表の行
    {
      "label": "中小企業の負担",
      "notes": {                                   // 触れた社だけ書く。無い社は「記載なし」
        "A": { "text": "人件費の増加と価格転嫁の難しさ", "evidence": [2] }
      }
    }
  ]
}
```

- 画面の「社の数」より `outlets` が少ないと、「◯社分しか見つかりませんでした」と出して、ある分だけ表示する
- 「社の数」を減らすと、`outlets` の先頭から表示する（`topicSummary` などの文章は自動では変わらない）
- データの文字はすべてエスケープしてから表示する（HTML は効かない）

## 画面の並び

1. 入力（出来事・期間・社の数・比べる）
2. 見出しのブロック（指定期間・見つかった記事の期間・時点・社数と本数、見出し、ひとこと、共通の事実）
3. 論点の表（ひとこと入り表）：上に `topicSummary`、列の上に社の色の線、論点名の下に「◯社中 ◯社」、触れていない社は灰色で「記載なし」
4. 各社の焦点（カード）：焦点・要約（2行、「続き」で全文）・日付の帯・最初と最新の日付。2つ選ぶと下に 2社比較
5. 出典（畳んである）
6. 「データ提供：GaranAI」の表示

## GaranAI の利用ルールで守ること

- 記事の本文はそのまま表示しない（要約・一言・タイトル・日付・出典・リンクだけ）
- 取得したデータを保存・キャッシュしない（この画面も localStorage などには何も保存しない）
- 「データ提供：GaranAI」と各記事の出典を表示する
- GaranAI の認証情報（client_id / client_secret / トークン）を画面側に置かない。トークン取得と検索はシステム側で行う
