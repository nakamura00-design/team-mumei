"""パイプライン全体で使うデータ構造。"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Optional


@dataclass
class Chunk:
    """GaranAI RAG API が返す 1 チャンク。"""
    body: str
    title: Optional[str]
    pub: Optional[str]
    src_name: Optional[str]
    src_url: Optional[str]
    hid: Optional[str]
    score: float = 0.0
    purposes: list[str] = field(default_factory=list)


@dataclass
class Article:
    """チャンクから復元した 1 記事。"""
    aid: str
    hid: str
    source: str          # 媒体名 (src.name)
    url: str
    title: str
    pub: Optional[str]
    body: str
    vid: str = ""        # 独立した情報源 ID（共同配信の転載はまとめて同じ vid）
    score: float = 0.0


@dataclass
class Sentence:
    sid: int             # 全記事を通した連番。埋め込み行列の行番号と一致する
    aid: str             # 記事 ID（同じ記事の文は共通）
    hid: str
    vid: str
    pos: int             # 記事内の位置。見出しは -1
    role: str            # "title" | "lead" | "body"
    text: str            # 対応付けの単位（長い文は読点で分けた節）
    norm: str
    full: str = ""       # 節の元になった文全体（フレーミングはこちらで判定する）
    clause: int = 0      # 文の中の節の番号


@dataclass
class Edge:
    i: int
    j: int
    cos: float
    csls: float
    kind: str = "strong"           # "strong" | "grey"
    conflict: Optional[dict] = None  # 数値・否定の食い違い


@dataclass
class FactUnit:
    """対応付けでまとまった事実のまとまり (FU)。"""
    fid: int
    members: list[int]             # sid のリスト（1 記事につき最大 1 文）
    aids: list[str]
    vids: list[str]
    support: int                   # 異なる vid の数
    cls: str = ""                  # core | partial | skirt_candidate | skirt
    label: list[str] = field(default_factory=list)
    conflicts: list[dict] = field(default_factory=list)
    topic: int = -1
