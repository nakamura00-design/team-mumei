"""記事（コア・差分）→ ひとり語りの台本。

入力は、同じ出来事を報じた複数紙の記事。内容は次の2つに分かれる。
- コア: 多くの新聞が共通して伝えている内容（出来事の骨格）
- 差分: 1〜2紙だけが伝えている内容（必ず出典を添えて読む）
コアと差分を入力で渡さなかったときは、LLMが記事を読み比べて自分で見分ける。

台本は LLM への1回の呼び出しで、最初から最後まで通して書く。
Thesis_Podcast の台本プロンプトから「耳で分かる日本語」と「音声合成向けの表記」の規則を引き継いでいる。
"""

from __future__ import annotations

import csv
import json
import re
from dataclasses import dataclass, field
from pathlib import Path

from news_compare.compare import parse_llm_json
from news_compare.llm import LLM

CHARS_PER_MINUTE = 300          # 日本語の読み上げは1分あたり約300字
DEFAULT_TARGET_CHARS = 1500     # 約5分
SCRIPT_MAX_TOKENS = 6000

SCRIPT_SYSTEM = """あなたはニュースのポッドキャストの台本作家です。同じ出来事を報じた複数の新聞記事をもとに、
ひとりの読み手が読み上げる台本を書きます。対話ではありません。話し手はひとりだけです。

# 内容の扱い
- 使ってよいのは、渡された記事・コア・差分に書かれていることだけ。背景知識や推測で補わない
- コア（多くの新聞に共通する内容）は、出来事の骨格として、出典を付けずに事実として伝える
- 差分（1〜2紙だけが伝える内容）は、必ずどの新聞の報道かを添えて伝える。
  例:「A新聞によると」「この点に触れているのは、B新聞とC新聞です」
  差分を、各紙が一致した事実のように言わない
- 新聞によって数字や表現が食い違うときは、どちらかに寄せず、食い違っていることをそのまま伝える
- 新聞を評価しない（偏っている、詳しい、正確だ、などと言わない）。何を伝えているかだけを言う
- 数値は正確に言う。丸めるときは「約」をつけ、別の数にしない。根拠にならない数字は並べない
- 差分はすべて台本に入れる。細かいものは、ほかの文の中で一言触れるだけでよい
- 意見、予想、呼びかけを足さない

# 流れ
- 冒頭で、何が起きたのかを一、二文で言い切る。挨拶は短く。なくてもよい
- 続けてコアで出来事の全体像を伝える。差分は、話題のつながりがよい場所で、出典を添えて紹介する
  （コアのあとにまとめても、コアの途中に織り込んでもよい）
- 締めは、出来事の要点をひとことで振り返って終える。新しい問いを投げて終わらない

# 耳で分かること
- 1つの文は60字以内。長い修飾は文を分ける
- 「〜性」「〜化」のような抽象的な名詞は、動詞と具体的な名詞に開く
- 固有名詞を3つ以上続けて並べない
- 「〜によりますと」のような同じ言い回しを続けて使わない。出典の添え方に変化をつける
- 「ここからは」「以上が」のような、構成の実況は最小限にする

# 表記（音声合成のため）
- 読み上げる言葉だけを書く。見出し、話者名、ト書き、箇条書き、番号、括弧書きを入れない
- 記号は読点・句点・疑問符だけを使う
- 数字は読みどおりに書く（二千二十六年、十二月一日、約百二十人）
- 1文字ずつ読む略語は音で書く（エーアイ、ジェイアール）
- 読みが難しい固有名詞は、ひらがなで書く

# 出力
次の JSON だけを出力する（前後に文章やコードフェンスを付けない）:
{"title": "番組のタイトル（短く）", "paragraphs": ["段落1の本文", "段落2の本文"]}
段落は話のまとまりごとに分ける（1段落は百五十〜三百字ほど）。"""


class InputError(ValueError):
    pass


class ScriptError(RuntimeError):
    pass


@dataclass(frozen=True)
class Article:
    source: str
    text: str


@dataclass(frozen=True)
class Diff:
    text: str
    sources: tuple[str, ...]


@dataclass
class NewsEvent:
    title: str
    articles: list[Article] = field(default_factory=list)
    core: list[str] = field(default_factory=list)
    diffs: list[Diff] = field(default_factory=list)


@dataclass
class Script:
    title: str
    paragraphs: list[str]

    def to_text(self) -> str:
        """1行目がタイトル、空行のあとに段落を空行区切りで並べる（手で直しやすい形）"""
        return "\n\n".join([self.title, *self.paragraphs]) + "\n"

    @classmethod
    def from_text(cls, text: str) -> Script:
        blocks = [b.strip() for b in re.split(r"\n\s*\n", text.strip()) if b.strip()]
        if len(blocks) < 2:
            raise ScriptError("台本ファイルには、タイトルと1つ以上の段落が必要です")
        return cls(title=blocks[0], paragraphs=blocks[1:])

    @property
    def chars(self) -> int:
        return sum(len(p) for p in self.paragraphs)


# ---------------------------------------------------------------- 入力の読み込み

def _split_sources(value) -> tuple[str, ...]:
    """["A新聞","B新聞"] も "A新聞|B新聞" / "A新聞、B新聞" も受け付ける"""
    if isinstance(value, (list, tuple)):
        items = value
    else:
        items = re.split(r"[|、,／/]", str(value or ""))
    return tuple(s.strip() for s in items if str(s).strip())


def _check(event: NewsEvent, path: Path) -> NewsEvent:
    if not (event.articles or event.core or event.diffs):
        raise InputError(f"{path} に記事（articles）もコア・差分も見つかりません")
    for d in event.diffs:
        if not d.sources:
            raise InputError(f"差分に出典（sources）がありません: {d.text[:30]}…")
    return event


def load_json(path: Path) -> NewsEvent:
    """
    {
      "title": "出来事の名前（任意）",
      "articles": [{"source": "A新聞", "text": "記事本文"}],
      "core": ["各紙に共通する内容"],                     ← 任意
      "diffs": [{"text": "一部の社だけの内容", "sources": ["A新聞"]}]  ← 任意
    }
    """
    try:
        data = json.loads(path.read_text(encoding="utf-8-sig"))
    except json.JSONDecodeError as exc:
        raise InputError(f"{path} をJSONとして読めません: {exc}") from exc
    if not isinstance(data, dict):
        raise InputError("JSONの一番外側は {...}（オブジェクト）にしてください")

    articles = [
        Article(str(a.get("source", "")).strip() or "（出典名なし）", str(a.get("text", "")).strip())
        for a in data.get("articles", [])
        if isinstance(a, dict) and str(a.get("text", "")).strip()
    ]
    core = [str(c).strip() for c in data.get("core", []) if str(c).strip()]
    diffs = [
        Diff(str(d.get("text", "")).strip(), _split_sources(d.get("sources", d.get("source"))))
        for d in data.get("diffs", [])
        if isinstance(d, dict) and str(d.get("text", "")).strip()
    ]
    return _check(NewsEvent(str(data.get("title", "")).strip(), articles, core, diffs), path)


def load_csv(path: Path) -> NewsEvent:
    """
    列: type, source, text（type は任意。無ければ全行を記事として扱う）
      type=article … 記事本文（source=新聞名）
      type=core    … 各紙に共通する内容（source は空でよい）
      type=diff    … 一部の社だけの内容（source に新聞名。複数なら "A新聞|B新聞"）
      type=title   … 出来事の名前（text に書く）
    """
    with path.open(encoding="utf-8-sig", newline="") as f:     # Excel が付ける BOM も読める
        rows = list(csv.DictReader(f))
    if not rows or "text" not in rows[0]:
        raise InputError(f"{path} に text 列がありません（列: type, source, text）")

    event = NewsEvent(title="")
    for row in rows:
        kind = (row.get("type") or "article").strip().lower()
        text = (row.get("text") or "").strip()
        source = (row.get("source") or "").strip()
        if not text:
            continue
        if kind == "article":
            event.articles.append(Article(source or "（出典名なし）", text))
        elif kind == "core":
            event.core.append(text)
        elif kind == "diff":
            event.diffs.append(Diff(text, _split_sources(source)))
        elif kind == "title":
            event.title = text
        else:
            raise InputError(f"type 列の値が不明です: {kind}（article / core / diff / title）")
    return _check(event, path)


def load_event(path: Path) -> NewsEvent:
    suffix = path.suffix.lower()
    if suffix == ".json":
        return load_json(path)
    if suffix == ".csv":
        return load_csv(path)
    raise InputError(f"入力は .json か .csv にしてください: {path.name}")


# ---------------------------------------------------------------- 台本を書く

def build_script_prompt(event: NewsEvent, target_chars: int = DEFAULT_TARGET_CHARS) -> str:
    minutes = max(1, round(target_chars / CHARS_PER_MINUTE))
    lines = [
        f"【出来事】{event.title or '（入力に名前はありません。記事から読み取ってください）'}",
        f"【長さ】約{target_chars}字（読み上げて約{minutes}分）",
        "",
    ]
    sources = sorted({a.source for a in event.articles})
    if sources:
        lines.append(f"【新聞】{len(sources)}紙: " + "、".join(sources))
        lines.append("")

    if event.core or event.diffs:
        lines.append("【コア：多くの新聞に共通する内容（出典を付けずに事実として伝える）】")
        lines += [f"- {c}" for c in event.core] or ["（なし）"]
        lines.append("")
        lines.append("【差分：一部の新聞だけが伝えている内容（必ず出典を添える）】")
        lines += [f"- （{'・'.join(d.sources)}）{d.text}" for d in event.diffs] or ["（なし）"]
        lines.append("")
        if event.articles:
            lines.append("【記事本文】言い回しや細部の確認に使う。コアと差分の区別は上の整理に従う")
    else:
        lines.append(
            "【記事本文】コアと差分の整理はありません。記事を読み比べ、半数を超える新聞が伝えている内容を"
            "コア、それ以外（1〜2紙だけが伝えている内容）を差分として扱ってください"
        )
    for a in event.articles:
        lines.append(f"=== {a.source} ===")
        lines.append(a.text)
        lines.append("")
    return "\n".join(lines).rstrip() + "\n"


def parse_script(raw: str) -> Script:
    data = parse_llm_json(raw)
    if data is None:
        raise ScriptError(f"LLMの出力をJSONとして読めませんでした:\n{raw[:500]}")
    paragraphs = [str(p).strip() for p in data.get("paragraphs", []) if str(p).strip()]
    if not paragraphs:
        raise ScriptError(f"LLMの出力に段落（paragraphs）がありません:\n{raw[:500]}")
    title = str(data.get("title", "")).strip() or "ニュースポッドキャスト"
    return Script(title=title, paragraphs=paragraphs)


def generate_script(llm: LLM, event: NewsEvent, target_chars: int = DEFAULT_TARGET_CHARS) -> Script:
    raw = llm.chat(SCRIPT_SYSTEM, build_script_prompt(event, target_chars), max_tokens=SCRIPT_MAX_TOKENS)
    return parse_script(raw)
