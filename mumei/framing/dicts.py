"""辞書（YAML）の読み込み。辞書はすべて framing/dict/ にあり、チームで編集する。"""
from __future__ import annotations

import re
from functools import lru_cache
from pathlib import Path

import yaml

DICT_DIR = Path(__file__).parent / "dict"


@lru_cache(maxsize=None)
def load(name: str) -> dict:
    with open(DICT_DIR / f"{name}.yaml", encoding="utf-8") as f:
        return yaml.safe_load(f) or {}


@lru_cache(maxsize=1)
def holders() -> dict:
    return load("holders")


def holder_name(hid: str, fallback: str = "") -> str:
    return holders().get(hid, {}).get("name") or fallback or hid


def holder_region(hid: str) -> list[str]:
    return holders().get(hid, {}).get("region", ["全国"])


@lru_cache(maxsize=1)
def gazetteer() -> dict[str, str]:
    """地名 → 都道府県。"""
    raw = load("gazetteer")
    out: dict[str, str] = {}
    for pref, cities in raw.items():
        out[pref] = pref
        short = re.sub(r"(都|府|県)$", "", pref) if pref != "北海道" else pref
        if len(short) >= 2:
            out[short] = pref
        for c in cities or []:
            out[c] = pref
            base = re.sub(r"(市|町|村|区)$", "", c)
            if len(base) >= 2 and base not in out:
                out[base] = pref
    return out
