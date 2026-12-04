"""ニュース記事（同じ出来事 × 複数紙）→ ひとり語りのポッドキャスト

使い方:
  python make_podcast.py samples/sample_event.json              # 台本 → 音声（mp3）
  python make_podcast.py samples/sample_event.json --no-audio   # 台本だけ作る
  python make_podcast.py samples/sample_event.json --rewrite    # 保存済みの台本を捨てて書き直す
  python make_podcast.py samples/sample_event.csv --chars 1200  # 長さを変える（約300字で1分）

出力: podcast_out/<入力ファイル名>/script.txt と <入力ファイル名>.mp3
script.txt は手で直してよい。次に実行すると、直した台本のまま音声にする（--rewrite で作り直し）。
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from dotenv import load_dotenv

from news_compare.llm import LLMError, make_llm
from news_podcast.script import (
    CHARS_PER_MINUTE,
    DEFAULT_TARGET_CHARS,
    InputError,
    Script,
    ScriptError,
    generate_script,
    load_event,
)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="ニュース記事からひとり語りのポッドキャストを作る")
    parser.add_argument("input", type=Path, help="記事データ（.json または .csv）")
    parser.add_argument("--out", type=Path, default=Path("podcast_out"), help="出力先フォルダ")
    parser.add_argument("--chars", type=int, default=DEFAULT_TARGET_CHARS, help="台本の目安の文字数")
    parser.add_argument("--no-audio", action="store_true", help="台本だけ作り、音声は作らない")
    parser.add_argument("--rewrite", action="store_true", help="保存済みの台本があっても書き直す")
    args = parser.parse_args(argv)

    load_dotenv()
    name = args.input.stem
    out_dir = args.out / name
    out_dir.mkdir(parents=True, exist_ok=True)
    script_path = out_dir / "script.txt"

    try:
        event = load_event(args.input)
        print(f"入力: 記事{len(event.articles)}本 / コア{len(event.core)}件 / 差分{len(event.diffs)}件")

        if script_path.exists() and not args.rewrite:
            print(f"台本: 保存済みのものを使います（{script_path}）")
            script = Script.from_text(script_path.read_text(encoding="utf-8"))
        else:
            print("台本: 書いています…")
            script = generate_script(make_llm(), event, args.chars)
            script_path.write_text(script.to_text(), encoding="utf-8")
        print(f"  「{script.title}」{len(script.paragraphs)}段落・{script.chars}字"
              f"（約{script.chars / CHARS_PER_MINUTE:.1f}分）→ {script_path}")

        if args.no_audio:
            return 0
        from news_podcast.tts import TTSError, make_audio   # 音声を作るときだけ google-genai を読み込む

        try:
            audio = make_audio(script.paragraphs, out_dir, name)
        except TTSError as exc:
            print(f"エラー: {exc}", file=sys.stderr)
            return 1
        print(f"完成: {audio}")
        return 0
    except (InputError, ScriptError, LLMError) as exc:
        print(f"エラー: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
