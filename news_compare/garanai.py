"""GaranAI RAG search API client (beta).

Docs: https://api.garanai.net/beta-docs/
- Auth: OAuth 2.0 Client Credentials -> Bearer token (expires_in 3600s)
- Search: POST {API_BASE}/v1/rag/search with short keys (q, srt, l, fld ...)
"""

from __future__ import annotations

import time
from dataclasses import dataclass

import requests

DEFAULT_TOKEN_URL = (
    "https://idcs-47012173cd0e43aa84f5927c17222369.ap-westtokyo-idcs-1"
    ".identity.oci.svcl.jp:443/oauth2/v1/token"
)
SCOPE = "dep-beta:rag-data-api:call"
MAX_QUERY_CHARS = 500
MAX_LIMIT = 100
TOKEN_REFRESH_MARGIN_SEC = 60
VALID_SORTS = ("rel", "pa", "pd")


class GaranAIError(RuntimeError):
    """Raised when the token or search request fails."""


@dataclass(frozen=True)
class Chunk:
    score: float
    pos: int
    body: str
    title: str
    published: str
    source_name: str
    source_url: str
    holder_id: str


def parse_chunks(payload: dict) -> list[Chunk]:
    """Convert the API's `r` array into Chunk objects. Missing fields become ''."""
    chunks: list[Chunk] = []
    for item in payload.get("r") or []:
        fld = item.get("fld") or {}
        src = fld.get("src") or {}
        chunks.append(
            Chunk(
                score=float(item.get("s") or 0.0),
                pos=int(item.get("pos") or 0),
                body=fld.get("b") or "",
                title=fld.get("t") or "",
                published=fld.get("pub") or "",
                source_name=src.get("name") or "（出典名なし）",
                source_url=src.get("url") or "",
                holder_id=str(fld.get("hid") or ""),
            )
        )
    return chunks


class GaranAIClient:
    def __init__(
        self,
        client_id: str,
        client_secret: str,
        api_base: str,
        token_url: str = DEFAULT_TOKEN_URL,
        timeout: float = 20.0,
    ) -> None:
        if not (client_id and client_secret and api_base):
            raise GaranAIError(
                "GARANAI_CLIENT_ID / GARANAI_CLIENT_SECRET / GARANAI_API_BASE を .env に設定してください"
            )
        self._client_id = client_id
        self._client_secret = client_secret
        self._api_base = api_base.rstrip("/")
        self._token_url = token_url
        self._timeout = timeout
        self._token: str | None = None
        self._token_expires_at = 0.0

    def _get_token(self) -> str:
        if self._token and time.time() < self._token_expires_at - TOKEN_REFRESH_MARGIN_SEC:
            return self._token
        try:
            resp = requests.post(
                self._token_url,
                data={"grant_type": "client_credentials", "scope": SCOPE},
                auth=(self._client_id, self._client_secret),
                timeout=self._timeout,
            )
        except requests.RequestException as exc:
            raise GaranAIError(f"トークン取得に失敗しました: {exc}") from exc
        if resp.status_code != 200:
            raise GaranAIError(f"トークン取得に失敗しました (HTTP {resp.status_code})")
        data = resp.json()
        self._token = data["access_token"]
        self._token_expires_at = time.time() + float(data.get("expires_in", 3600))
        return self._token

    def search(self, query: str, limit: int = MAX_LIMIT, sort: str = "rel") -> list[Chunk]:
        q = query.strip()[:MAX_QUERY_CHARS]
        if not q:
            raise GaranAIError("検索語が空です")
        if sort not in VALID_SORTS:
            raise GaranAIError(f"sort は {VALID_SORTS} のどれかにしてください")
        body = {"q": q, "l": max(1, min(limit, MAX_LIMIT)), "srt": sort}
        try:
            resp = requests.post(
                f"{self._api_base}/v1/rag/search",
                json=body,
                headers={"Authorization": f"Bearer {self._get_token()}"},
                timeout=self._timeout,
            )
        except requests.RequestException as exc:
            raise GaranAIError(f"検索に失敗しました: {exc}") from exc
        if resp.status_code != 200:
            detail = ""
            try:
                problem = resp.json()
                detail = problem.get("detail") or problem.get("title") or ""
            except ValueError:
                pass
            raise GaranAIError(f"検索に失敗しました (HTTP {resp.status_code}) {detail}".strip())
        return parse_chunks(resp.json())


class MockGaranAIClient:
    """Offline stand-in so the UI can be built before credentials arrive.

    The texts are obviously dummy placeholders, not real articles.
    """

    def search(self, query: str, limit: int = MAX_LIMIT, sort: str = "rel") -> list[Chunk]:
        outlets = ["サンプル通信", "サンプル新聞A", "サンプル新聞B", "サンプル経済", "サンプル地方紙"]
        angles = ["経緯と事実関係", "経済への影響", "与野党の反応", "専門家の見方", "地域への影響"]
        chunks = []
        for i in range(min(limit, 15)):
            outlet = outlets[i % len(outlets)]
            angle = angles[(i // len(outlets) + i) % len(angles)]
            chunks.append(
                Chunk(
                    score=round(1.0 - i * 0.05, 2),
                    pos=i + 1,
                    body=f"（ダミー本文）「{query}」について、{outlet}は主に{angle}を中心に伝えている、という想定のテキストです。",
                    title=f"【ダミー】{query}：{angle}",
                    published=f"2026-12-0{(i % 3) + 1}T09:00:00+09:00",
                    source_name=outlet,
                    source_url="https://example.com/dummy",
                    holder_id=f"mock{i % len(outlets)}",
                )
            )
        return chunks
