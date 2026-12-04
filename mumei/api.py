"""FastAPI サーバー。

  uvicorn mumei.api:app --reload

GET /api/events                 決め打ちの出来事の一覧（config/events.yaml）
GET /api/analyze?event=<id>     出来事を GaranAI でその場で検索して分析（結果は保存しない）
GET /api/analyze?q=...&si=&un=  任意のクエリで分析
GET /api/demo                   架空のサンプル記事で分析（GaranAI を使わない）
GET /                           画面
"""
from __future__ import annotations

import os
from pathlib import Path
from typing import Optional

import yaml
from fastapi import FastAPI, HTTPException, Query
from fastapi.responses import FileResponse

from .analyze import analyze_articles, analyze_event
from .demo_data import sample_articles
from .garanai import GaranaiClient, GaranaiError

ROOT = Path(__file__).resolve().parent.parent
STATIC = Path(__file__).parent / "static"


def _load_dotenv() -> None:
    p = ROOT / ".env"
    if not p.exists():
        return
    for line in p.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            k, v = line.split("=", 1)
            os.environ.setdefault(k.strip(), v.strip())


_load_dotenv()
app = FastAPI(title="team-mumei")
client = GaranaiClient()


def _events() -> list[dict]:
    p = ROOT / "config" / "events.yaml"
    if not p.exists():
        return []
    return (yaml.safe_load(p.read_text(encoding="utf-8")) or {}).get("events", [])


@app.get("/api/events")
def events():
    return {"events": [{"id": e["id"], "title": e["title"]} for e in _events()], "garanai": client.configured}


@app.get("/api/analyze")
def analyze(
    event: Optional[str] = None,
    q: Optional[str] = None,
    si: Optional[str] = None,
    un: Optional[str] = None,
    max_articles: int = Query(6, ge=2, le=10),
):
    if event:
        ev = next((e for e in _events() if e["id"] == event), None)
        if not ev:
            raise HTTPException(404, "event not found")
        queries, si, un = ev["queries"], ev.get("since"), ev.get("until")
    elif q:
        queries = [q]
    else:
        raise HTTPException(400, "event か q を指定してください")
    try:
        return analyze_event(queries, since=si, until=un, client=client, max_articles=max_articles)
    except GaranaiError as e:
        raise HTTPException(502, str(e))


@app.get("/api/demo")
def demo(debug: bool = False):
    return analyze_articles(sample_articles(), debug=debug)


@app.get("/")
def index():
    return FileResponse(STATIC / "index.html")
