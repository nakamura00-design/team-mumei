"""④ 文の対応付け。

コサイン類似度をそのまま使うと
  (1) どの文とも似てしまう「ハブ」文が出る
  (2) 類似度の絶対値が出来事ごとにぶれる
という問題があるので、次の 3 つを重ねる。
  1. CSLS 補正: CSLS(x,y) = 2cos(x,y) - r(x) - r(y)。r は相手記事で近い k 文との平均類似度
  2. 記事ペアごとの相互最近傍 (MNN)
  3. 2 段階しきい値（強い対応 / グレー）。しきい値は「記事をまたいだ類似度分布のパーセンタイル」
     と埋め込みごとの下限 floor の大きいほう（ただし floor + cap を上限とする）
"""
from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
from itertools import combinations

import numpy as np

from ..models import Edge, Sentence


AUTO_RANGE = 0.04


@dataclass
class AlignConfig:
    k: int = 3
    p_hi: float = 96.0
    p_lo: float = 90.0
    floor_hi: float = 0.86
    floor_lo: float = 0.78
    cap: float = 0.06       # パーセンタイルでしきい値を上げすぎないための上限幅


def _topk_mean(m: np.ndarray, k: int, axis: int) -> np.ndarray:
    k = max(1, min(k, m.shape[axis]))
    part = -np.partition(-m, k - 1, axis=axis)
    part = np.take(part, range(k), axis=axis)
    return part.mean(axis=axis)


def align(sents: list[Sentence], E: np.ndarray, cfg: AlignConfig) -> tuple[list[Edge], dict]:
    """sents は見出しを除いた本文の文。E は sid で引ける埋め込み行列。"""
    by_article: dict[str, list[int]] = defaultdict(list)
    vid_of: dict[str, str] = {}
    for s in sents:
        by_article[s.aid].append(s.sid)
        vid_of[s.aid] = s.vid

    S = E @ E.T
    # しきい値: 別の情報源どうし（転載ペアを除く）の類似度分布から決める
    cross = []
    for a, b in combinations(by_article, 2):
        if vid_of[a] != vid_of[b]:
            cross.append(S[np.ix_(by_article[a], by_article[b])].ravel())
    # 自動しきい値: 同じ記事の中の単位どうしは「同じ話題の別の事実」なので、
    # 各単位と同じ記事内で最も近い単位との類似度の 75 パーセンタイル + 0.02 を「別の事実」の上限とみなす。
    # 記事の中で同じ事実を言い直すことがあるので、上位側は使わない。
    # 安全のため [floor_hi - AUTO_RANGE, floor_hi + cap] に収める（手で決めた値より上げすぎない）。
    within = []
    for ids in by_article.values():
        if len(ids) >= 2:
            sub = S[np.ix_(ids, ids)].copy()
            np.fill_diagonal(sub, -1.0)
            within.extend(sub.max(axis=1).tolist())
    method = "auto"
    if len(within) >= 5:
        null = float(np.percentile(within, 75))
        tau_hi = float(np.clip(null + 0.02, cfg.floor_hi - AUTO_RANGE, cfg.floor_hi + cfg.cap))
        tau_lo = tau_hi - (cfg.floor_hi - cfg.floor_lo)
    elif cross:
        method = "percentile"
        allv = np.concatenate(cross)
        tau_hi = float(np.clip(np.percentile(allv, cfg.p_hi), cfg.floor_hi, cfg.floor_hi + cfg.cap))
        tau_lo = float(np.clip(np.percentile(allv, cfg.p_lo), cfg.floor_lo, cfg.floor_lo + cfg.cap))
    else:
        method = "floor"
        tau_hi, tau_lo = cfg.floor_hi, cfg.floor_lo
    tau_lo = min(tau_lo, tau_hi)

    edges: list[Edge] = []
    for a, b in combinations(by_article, 2):
        A, B = by_article[a], by_article[b]
        sub = S[np.ix_(A, B)]
        rA = _topk_mean(sub, cfg.k, axis=1)
        rB = _topk_mean(sub, cfg.k, axis=0)
        csls = 2 * sub - rA[:, None] - rB[None, :]
        row_best = csls.argmax(axis=1)
        col_best = csls.argmax(axis=0)
        for ii, jj in enumerate(row_best):
            if col_best[jj] != ii:
                continue  # 相互最近傍でない
            cos, c = float(sub[ii, jj]), float(csls[ii, jj])
            if cos >= tau_hi and c > 0:
                edges.append(Edge(A[ii], B[jj], cos, c, "strong"))
            elif cos >= tau_lo:
                edges.append(Edge(A[ii], B[jj], cos, c, "grey"))
    return edges, {"tau_hi": round(tau_hi, 4), "tau_lo": round(tau_lo, 4), "method": method}
