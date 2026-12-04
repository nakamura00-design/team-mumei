"""③ 文のベクトル化。

- RuriEmbedder: 本番用。cl-nagoya/ruri-v3 系（sentence-transformers で読み込む）
- CharNgramEmbedder: モデル不要の代替（文字 n-gram TF-IDF）。テスト・オフライン用

どちらも L2 正規化済みの行列を返す。しきい値の下限 (floor) は埋め込みごとに値の分布が違うので
Embedder 側に持たせる。
"""
from __future__ import annotations

import logging
import os
from typing import Protocol

import numpy as np

log = logging.getLogger(__name__)


class Embedder(Protocol):
    name: str
    floor_hi: float   # 強い対応とみなすコサイン類似度の下限
    floor_lo: float   # グレーとみなす下限
    floor_topic: float  # 論点（FU のまとまり）を作るときの下限

    def encode(self, texts: list[str]) -> np.ndarray: ...


def _l2(x: np.ndarray) -> np.ndarray:
    n = np.linalg.norm(x, axis=1, keepdims=True)
    n[n == 0] = 1.0
    return x / n


class RuriEmbedder:
    name = "ruri-v3"
    # 実データ（2026-12-04 確認）: 同じ事実のペアは 0.896 以上、無関係なペアは 0.866 以下だった
    floor_hi = 0.88
    floor_lo = 0.86
    floor_topic = 0.87
    cap = 0.01   # パーセンタイルでしきい値を引き上げる幅の上限（転載で分布が上に偏るため小さく）

    def __init__(self, model_name: str | None = None, prefix: str | None = None, device: str | None = None):
        from sentence_transformers import SentenceTransformer  # 遅延 import

        self.model_name = model_name or os.environ.get("MUMEI_RURI_MODEL", "cl-nagoya/ruri-v3-130m")
        # ruri-v3 は用途別のプレフィックスを使う。文どうしの意味の近さを測る用途は空文字列
        # （モデルカードの指定に合わせて MUMEI_RURI_PREFIX で変えられる）
        self.prefix = prefix if prefix is not None else os.environ.get("MUMEI_RURI_PREFIX", "")
        self.model = SentenceTransformer(self.model_name, device=device)

    def encode(self, texts: list[str]) -> np.ndarray:
        if not texts:
            return np.zeros((0, 1), dtype=np.float32)
        emb = self.model.encode([self.prefix + t for t in texts], convert_to_numpy=True, normalize_embeddings=True)
        return emb.astype(np.float32)


class CharNgramEmbedder:
    """入力文だけで TF-IDF を学習する簡易埋め込み。言い換えには弱いが、モデルなしで動く。"""

    name = "char-ngram"
    cap = 0.06
    # 文字 n-gram は言い換えに弱く値が低めに出るので、下限も低くする（相互最近傍で誤対応を抑える）
    floor_hi = 0.25
    floor_lo = 0.18
    floor_topic = 0.18

    def __init__(self, ngram_range: tuple[int, int] = (2, 3)):
        self.ngram_range = ngram_range

    def encode(self, texts: list[str]) -> np.ndarray:
        from sklearn.feature_extraction.text import TfidfVectorizer

        if not texts:
            return np.zeros((0, 1), dtype=np.float32)
        vec = TfidfVectorizer(analyzer="char", ngram_range=self.ngram_range, sublinear_tf=True)
        x = vec.fit_transform(texts).toarray().astype(np.float32)
        return _l2(x)


_cached: Embedder | None = None


def get_embedder() -> Embedder:
    """MUMEI_EMBEDDER=ruri|char。ruri が読み込めないときは char に切り替えて警告を出す。

    モデル（重み）はプロセス内で 1 回だけ読み込む。これは GaranAI のデータのキャッシュではない。
    """
    global _cached
    if _cached is not None:
        return _cached
    kind = os.environ.get("MUMEI_EMBEDDER", "ruri").lower()
    if kind == "ruri":
        try:
            _cached = RuriEmbedder()
            return _cached
        except Exception as e:  # pragma: no cover - 環境依存
            log.warning("ruri-v3 を読み込めないため char-ngram に切り替えます: %s", e)
    _cached = CharNgramEmbedder()
    return _cached
