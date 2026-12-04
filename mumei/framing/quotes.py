"""前処理: 地の文と「」の中の引用を分ける。

「」の中の「〜すべきだ」は話者の意見で、新聞社の意見ではない。
モダリティ判定は地の文だけを、情報源の判定は引用を使う。
"""
from __future__ import annotations

import re
from dataclasses import dataclass

QUOTE_RE = re.compile(r"「([^「」]*)」")


@dataclass
class Split:
    narrative: str          # 引用を「Q」に置き換えた地の文
    quotes: list[str]       # 引用の中身


def split_quotes(text: str) -> Split:
    quotes = QUOTE_RE.findall(text)
    narrative = QUOTE_RE.sub("「Q」", text)
    return Split(narrative, quotes)
