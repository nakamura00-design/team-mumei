"""抽出器 1〜3 をまとめて文ごとの特徴量を作り、抽出器5（フレーム）のスコアを付ける。"""
from __future__ import annotations

from dataclasses import dataclass, field
from functools import lru_cache
from typing import Optional

from ..nlp import normalize
from ..pipeline.guards import numbers
from . import attribution, dicts, locality, modality


@dataclass
class SentenceFeatures:
    sid: int
    aid: str
    modality: modality.ModalityResult
    sources: list[attribution.SourceResult]
    locality: locality.LocalityResult
    units: set[str]
    frames: dict[str, float] = field(default_factory=dict)
    frame_evidence: dict[str, list[str]] = field(default_factory=dict)


@lru_cache(maxsize=1)
def _frames() -> dict:
    return dicts.load("frames")["frames"]


def _match(when: dict, f: SentenceFeatures) -> bool:
    for key, vals in when.items():
        if key == "modality_in" and f.modality.category not in vals:
            return False
        if key == "source_in" and not any(s.category in vals for s in f.sources):
            return False
        if key == "stance_in" and not any(s.stance in vals for s in f.sources):
            return False
        if key == "locality_in" and f.locality.tag not in vals:
            return False
        if key == "unit_in" and not (f.units & set(vals)):
            return False
    return True


def score(text: str, f: SentenceFeatures) -> None:
    t = normalize(text)
    for name, spec in _frames().items():
        sc, ev = 0.0, []
        for w, wt in (spec.get("lex") or {}).items():
            if w in t:
                sc += float(wt)
                ev.append(w)
        for b in spec.get("boosts") or []:
            if _match(b["when"], f):
                sc += float(b["weight"])
                ev.append("+" + ",".join(f"{k}" for k in b["when"]))
        if sc > 0:
            f.frames[name] = sc
            f.frame_evidence[name] = ev


def featurize(sid: int, aid: str, hid: str, text: str, event_prefs: list[str]) -> SentenceFeatures:
    f = SentenceFeatures(
        sid=sid,
        aid=aid,
        modality=modality.classify(text),
        sources=attribution.extract(text),
        locality=locality.classify(text, hid, event_prefs),
        units=set(numbers(text)),
    )
    score(text, f)
    return f


def top_frames(agg: dict[str, float], k: int = 2) -> list[tuple[str, float]]:
    total = sum(agg.values()) or 1.0
    return [(n, round(v / total, 3)) for n, v in sorted(agg.items(), key=lambda x: -x[1])[:k]]


def frame_names() -> list[str]:
    return list(_frames().keys())


def opinion_title(title: str) -> Optional[str]:
    return modality.is_opinion_article(title)
