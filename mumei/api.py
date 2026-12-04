"""FastAPI サーバー。

  uvicorn mumei.api:app --reload

GET /api/events                 決め打ちの出来事の一覧（config/events.yaml）
GET /api/analyze?event=<id>     出来事を GaranAI でその場で検索して分析（結果は保存しない）
GET /api/analyze?q=...&si=&un=  任意のクエリで分析
GET /api/demo                   架空のサンプル記事で分析（GaranAI を使わない）
GET /api/compare?q=&from=&to=&outlets=   shell（画面の側）の形式で返す。demo=1 で架空サンプル
POST /api/compare/csv           手元の CSV で動作確認（保存しない）
GET /                           画面（shell/index.html に bridge.js を差し込んで返す）
GET /classic                    旧画面（mumei/static/index.html）
"""
from __future__ import annotations

import os
from pathlib import Path
from typing import Optional

import logging
import traceback

import httpx
import yaml
from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from .analyze import analyze_articles, analyze_event
from .demo_data import sample_articles
from .garanai import GaranaiClient, GaranaiError
from .csv_input import articles_from_csv, query_from_csv
from .shell_adapter import period_to_range, to_shell

ROOT = Path(__file__).resolve().parent.parent
STATIC = Path(__file__).parent / "static"
SHELL = ROOT / "shell"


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
log = logging.getLogger("mumei")


@app.exception_handler(Exception)
async def _unhandled(request: Request, exc: Exception):
    """想定外のエラーも JSON で返し、画面に原因を出す（詳細はターミナルに出る）。"""
    log.error("unhandled error on %s\n%s", request.url.path, traceback.format_exc())
    return JSONResponse(status_code=500, content={"detail": f"{type(exc).__name__}: {exc}"})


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
    except httpx.HTTPError as e:
        # 接続できない・タイムアウトなど（GARANAI_API_BASE の誤りが多い）
        raise HTTPException(502, f"GaranAI に接続できません（{type(e).__name__}）。.env の GARANAI_API_BASE を確認してください")


@app.get("/api/demo")
def demo(debug: bool = False):
    return analyze_articles(sample_articles(), debug=debug)


@app.get("/api/compare")
def compare(
    q: Optional[str] = None,
    from_: Optional[str] = Query(None, alias="from"),
    to: Optional[str] = None,
    outlets: int = Query(4, ge=2, le=6),
    demo: bool = False,
):
    """shell（画面の側）のデータ形式で返す。"""
    if demo:
        res = analyze_articles(sample_articles())
        return to_shell(res, "【架空】見浦川の氾濫（サンプル）", {"from": "2026-07-04", "to": "2026-07-06"}, max_outlets=outlets)
    if not q:
        raise HTTPException(400, "調べたい出来事を入力してください")
    period = {"from": from_, "to": to} if from_ and to else None
    si, un = period_to_range(period)
    try:
        res = analyze_event([q], since=si, until=un, client=client, max_articles=outlets)
    except GaranaiError as e:
        raise HTTPException(502, str(e))
    except httpx.HTTPError as e:
        raise HTTPException(502, f"GaranAI に接続できません（{type(e).__name__}）。.env の GARANAI_API_BASE を確認してください")
    return to_shell(res, q, period, max_outlets=outlets)


@app.post("/api/compare/csv")
async def compare_csv(request: Request, outlets: int = Query(6, ge=2, le=6)):
    """手元の CSV（本文つき）で動作確認する。受け取った CSV はその場で分析するだけで保存しない。"""
    raw = await request.body()
    if len(raw) > 5_000_000:
        raise HTTPException(413, "CSV が大きすぎます（5MB まで）")
    text = raw.decode("utf-8-sig", errors="replace")
    arts = articles_from_csv(text, max_articles=outlets)
    if not arts:
        raise HTTPException(400, "CSV から記事を読み取れませんでした（列名を確認してください）")
    res = analyze_articles(arts)
    return to_shell(res, query_from_csv(text), None, max_outlets=outlets)


@app.get("/", response_class=HTMLResponse)
def index():
    """shell/index.html はそのまま使い、bridge.js の読み込みだけを差し込む（shell のファイルは書き換えない）。"""
    html = (SHELL / "index.html").read_text(encoding="utf-8")
    return html.replace("</body>", '<script src="/bridge.js"></script>\n</body>', 1)


@app.get("/bridge.js")
def bridge():
    return FileResponse(STATIC / "bridge.js", media_type="text/javascript")


@app.get("/classic")
def classic():
    return FileResponse(STATIC / "index.html")


app.mount("/assets", StaticFiles(directory=SHELL / "assets"), name="shell-assets")
app.mount("/examples", StaticFiles(directory=SHELL / "examples", html=True), name="shell-examples")
