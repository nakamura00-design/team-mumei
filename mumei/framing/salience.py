"""抽出器4: 何を強調しているか。対応付けの結果を再利用する（コアの文も含む全文が対象）。

- 見出しがどの FU に当たるか（見出しと最も近い自社本文の文が属する FU）
- リード（先頭 2 文）がどの FU か
- 位置の重み w = 1/(1+pos)、見出しに当たる FU には TITLE_BONUS を足す
- 論点ごとの紙面配分（記事の文のうち何割をその論点に使ったか）
"""
from __future__ import annotations

from collections import Counter, defaultdict

import numpy as np

from ..models import Article, FactUnit, Sentence

TITLE_BONUS = 2.0


def compute(articles: list[Article], sents: list[Sentence], fus: list[FactUnit], E: np.ndarray) -> dict[str, dict]:
    fid_of = {m: fu.fid for fu in fus for m in fu.members}
    topic_of = {fu.fid: fu.topic for fu in fus}
    body = defaultdict(list)
    titles = {}
    for s in sents:
        if s.role == "title":
            titles[s.aid] = s
        else:
            body[s.aid].append(s)

    out = {}
    for a in articles:
        bs = body.get(a.aid, [])
        weights: dict[int, float] = defaultdict(float)
        for s in bs:
            if s.sid in fid_of:
                weights[fid_of[s.sid]] += 1.0 / (1 + s.pos)
        title_fid = None
        if a.aid in titles and bs:
            t = titles[a.aid]
            sims = [float(E[t.sid] @ E[s.sid]) for s in bs]
            best = bs[int(np.argmax(sims))]
            title_fid = fid_of.get(best.sid)
            if title_fid is not None:
                weights[title_fid] += TITLE_BONUS
        lead_fids = [fid_of[s.sid] for s in bs if s.role == "lead" and s.sid in fid_of]
        share = Counter(topic_of[fid_of[s.sid]] for s in bs if s.sid in fid_of)
        n = sum(share.values()) or 1
        out[a.aid] = {
            "title_fid": title_fid,
            "lead_fids": lead_fids,
            "weights": dict(sorted(weights.items(), key=lambda x: -x[1])),
            "topic_share": {t: round(c / n, 3) for t, c in share.items()},
        }
    return out
