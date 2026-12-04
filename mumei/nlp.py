"""Sudachi による形態素解析の薄いラッパー。"""
from __future__ import annotations

import unicodedata
from dataclasses import dataclass
from functools import lru_cache

from sudachipy import dictionary, tokenizer as sudachi_tokenizer

_MODE = sudachi_tokenizer.Tokenizer.SplitMode.C


@dataclass(frozen=True)
class Token:
    surface: str
    pos: tuple[str, ...]
    norm: str       # 正規化形
    base: str       # 辞書形

    @property
    def is_content(self) -> bool:
        p0, p1 = self.pos[0], self.pos[1]
        if p0 == "名詞" and p1 not in ("数詞",):
            return True
        if p0 == "動詞" and p1 != "非自立可能":
            return True
        if p0 == "形容詞" and p1 != "非自立可能":
            return True
        return False

    @property
    def is_proper(self) -> bool:
        return self.pos[0] == "名詞" and self.pos[1] == "固有名詞"


@lru_cache(maxsize=1)
def _tokenizer():
    d = dictionary.Dictionary()
    # SudachiPy の新しい版は tokenizer()、古い版は create() しかない
    if hasattr(d, "tokenizer"):
        return d.tokenizer(mode=_MODE)
    return d.create(_MODE)


def normalize(text: str) -> str:
    text = unicodedata.normalize("NFKC", text)
    return " ".join(text.split())


@lru_cache(maxsize=4096)
def tokenize(text: str) -> tuple[Token, ...]:
    toks = []
    for m in _tokenizer().tokenize(text):
        toks.append(Token(m.surface(), tuple(m.part_of_speech()), m.normalized_form(), m.dictionary_form()))
    return tuple(toks)


STOPWORDS = {
    "為る", "居る", "成る", "有る", "言う", "云う", "事", "物", "者", "所", "為", "様", "方",
    "日", "年", "月", "時", "今回", "同", "氏", "さん", "等", "中", "後", "前", "上", "下",
    "見る", "出来る", "行く", "来る", "思う", "よう", "ため", "これ", "それ", "こと", "もの",
    "因る", "依る", "よる", "出る", "次ぐ", "相次ぐ", "否む", "出す", "含む", "通る",
}


def content_words(text: str, nouns_only: bool = False) -> list[str]:
    """内容語（正規化形）を出現順に返す。"""
    out = []
    for t in tokenize(text):
        if not t.is_content or t.norm in STOPWORDS or len(t.norm) <= 1:
            continue
        if nouns_only and t.pos[0] != "名詞":
            continue
        out.append(t.norm)
    return out


def proper_nouns(text: str) -> list[tuple[str, str]]:
    """(表層, 下位分類: 人名/地名/一般 など) のリスト。"""
    return [(t.surface, t.pos[2]) for t in tokenize(text) if t.is_proper]
