"""GaranAI RAG 用データ API のクライアント。

利用規約上の注意（必ず守る）:
- 検索結果は保存しない（蓄積・キャッシュ禁止）。リクエストのたびに都度 API を叩く。
- メモリ上にキャッシュしてよいのはアクセストークンだけ（ドキュメントで再利用が推奨されている）。
- 取得結果をそのまま・要約・翻訳して出力しない。必ず自分たちの分析で加工する。
- 取得結果でモデルを学習・ファインチューニングしない。
"""
from __future__ import annotations

import os
import threading
import time
from typing import Any, Optional

import httpx

from .models import Chunk

DEFAULT_TOKEN_URL = (
    "https://idcs-47012173cd0e43aa84f5927c17222369.ap-westtokyo-idcs-1.identity.oci.svcl.jp:443/oauth2/v1/token"
)
SCOPE = "dep-beta:rag-data-api:call"
FIELDS = ["b", "t", "pub", "src.name", "src.url", "hid", "p"]


class GaranaiError(RuntimeError):
    pass


class GaranaiClient:
    def __init__(
        self,
        client_id: Optional[str] = None,
        client_secret: Optional[str] = None,
        api_host: Optional[str] = None,
        token_url: Optional[str] = None,
        timeout: float = 20.0,
    ):
        self.client_id = client_id or os.environ.get("GARANAI_CLIENT_ID", "")
        self.client_secret = client_secret or os.environ.get("GARANAI_CLIENT_SECRET", "")
        # news_compare と同じ GARANAI_API_BASE を使う（旧名 GARANAI_API_HOST も読む）
        self.api_host = (
            api_host or os.environ.get("GARANAI_API_BASE") or os.environ.get("GARANAI_API_HOST", "")
        ).rstrip("/")
        self.token_url = token_url or os.environ.get("GARANAI_TOKEN_URL", DEFAULT_TOKEN_URL)
        self.timeout = timeout
        self._token: Optional[str] = None
        self._token_exp = 0.0
        self._lock = threading.Lock()

    @property
    def configured(self) -> bool:
        return bool(self.client_id and self.client_secret and self.api_host)

    # --- 認証（トークンのみメモリ上で再利用する） ---
    def _get_token(self) -> str:
        with self._lock:
            if self._token and time.time() < self._token_exp - 60:
                return self._token
            r = httpx.post(
                self.token_url,
                data={
                    "grant_type": "client_credentials",
                    "client_id": self.client_id,
                    "client_secret": self.client_secret,
                    "scope": SCOPE,
                },
                timeout=self.timeout,
            )
            if r.status_code != 200:
                raise GaranaiError(f"token request failed: {r.status_code}")
            d = r.json()
            self._token = d["access_token"]
            self._token_exp = time.time() + int(d.get("expires_in", 3600))
            return self._token

    # --- 検索 ---
    def search(
        self,
        q: str,
        *,
        since: Optional[str] = None,
        until: Optional[str] = None,
        exclude_holders: Optional[list[str]] = None,
        smin: Optional[float] = None,
        sort: str = "rel",
        offset: int = 0,
        limit: int = 100,
    ) -> dict[str, Any]:
        if not self.configured:
            raise GaranaiError("GARANAI_CLIENT_ID / GARANAI_CLIENT_SECRET / GARANAI_API_BASE が未設定です")
        body: dict[str, Any] = {"q": q, "srt": sort, "o": offset, "l": limit, "fld": FIELDS}
        flt: dict[str, Any] = {}
        if since:
            flt["si"] = since
        if until:
            flt["un"] = until
        if exclude_holders:
            flt["exh"] = exclude_holders[:10]
        if smin is not None:
            flt["smin"] = smin
        if flt:
            body["flt"] = flt
        r = httpx.post(
            f"{self.api_host}/v1/rag/search",
            json=body,
            headers={"Authorization": f"Bearer {self._get_token()}"},
            timeout=self.timeout,
        )
        if r.status_code == 401:
            # トークン失効の可能性。1 回だけ取り直す
            self._token = None
            r = httpx.post(
                f"{self.api_host}/v1/rag/search",
                json=body,
                headers={"Authorization": f"Bearer {self._get_token()}"},
                timeout=self.timeout,
            )
        if r.status_code != 200:
            detail = ""
            try:
                detail = r.json().get("detail", "")
            except Exception:
                pass
            raise GaranaiError(f"search failed: {r.status_code} {detail}")
        return r.json()

    def collect(
        self,
        queries: list[str],
        *,
        since: Optional[str] = None,
        until: Optional[str] = None,
        pages: int = 2,
        limit: int = 100,
    ) -> list[Chunk]:
        """複数クエリ × 複数ページでチャンクを集める（重複は除く）。結果は保存しない。"""
        seen: set[tuple] = set()
        out: list[Chunk] = []
        for q in queries:
            for p in range(pages):
                res = self.search(q, since=since, until=until, offset=p * limit, limit=limit)
                rows = res.get("r", [])
                for row in rows:
                    f = row.get("fld", {})
                    src = f.get("src") or {}
                    key = (src.get("url"), f.get("b"))
                    if key in seen:
                        continue
                    seen.add(key)
                    out.append(
                        Chunk(
                            body=f.get("b") or "",
                            title=f.get("t"),
                            pub=f.get("pub"),
                            src_name=src.get("name"),
                            src_url=src.get("url"),
                            hid=f.get("hid"),
                            score=float(row.get("s", 0.0)),
                            purposes=list(f.get("p") or []),
                        )
                    )
                if len(rows) < limit:
                    break
        return out
