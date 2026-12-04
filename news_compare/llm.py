"""Thin wrapper so the team can switch LLMs with .env only.

LLM_PROVIDER=anthropic  -> ANTHROPIC_API_KEY, LLM_MODEL (default claude-sonnet-5-5)
LLM_PROVIDER=openai     -> OPENAI_API_KEY, LLM_MODEL, OPENAI_BASE_URL (optional,
                           also works for OpenAI-compatible endpoints the venue provides)
LLM_PROVIDER=mock       -> no network, returns a fixed JSON (for UI work)
"""

from __future__ import annotations

import json
import os
from typing import Protocol

DEFAULT_MAX_TOKENS = 2000


class LLM(Protocol):
    def chat(self, system: str, user: str, max_tokens: int = DEFAULT_MAX_TOKENS) -> str: ...


class LLMError(RuntimeError):
    pass


class AnthropicLLM:
    def __init__(self, model: str) -> None:
        import anthropic

        if not os.getenv("ANTHROPIC_API_KEY"):
            raise LLMError("ANTHROPIC_API_KEY を .env に設定してください")
        self._client = anthropic.Anthropic()
        self._model = model

    def chat(self, system: str, user: str, max_tokens: int = DEFAULT_MAX_TOKENS) -> str:
        msg = self._client.messages.create(
            model=self._model,
            max_tokens=max_tokens,
            system=system,
            messages=[{"role": "user", "content": user}],
        )
        return "".join(block.text for block in msg.content if block.type == "text")


class OpenAILLM:
    def __init__(self, model: str) -> None:
        from openai import OpenAI

        if not os.getenv("OPENAI_API_KEY"):
            raise LLMError("OPENAI_API_KEY を .env に設定してください")
        self._client = OpenAI(base_url=os.getenv("OPENAI_BASE_URL") or None)
        self._model = model

    def chat(self, system: str, user: str, max_tokens: int = DEFAULT_MAX_TOKENS) -> str:
        resp = self._client.chat.completions.create(
            model=self._model,
            max_tokens=max_tokens,
            messages=[{"role": "system", "content": system}, {"role": "user", "content": user}],
        )
        return resp.choices[0].message.content or ""


class MockLLM:
    def chat(self, system: str, user: str, max_tokens: int = DEFAULT_MAX_TOKENS) -> str:
        if "検索キーワード" in system:
            return "ダミー 検索語"
        if "ポッドキャスト" in system:
            return json.dumps(
                {
                    "title": "（ダミー）今日のニュース",
                    "paragraphs": [
                        "（ダミー台本）各紙が共通して伝えている出来事の骨格を、ここで読み上げます。",
                        "（ダミー台本）一部の新聞だけが伝えている内容は、出典を添えてここで紹介します。",
                    ],
                },
                ensure_ascii=False,
            )
        return json.dumps(
            {
                "outlets": [
                    {"source": "サンプル通信", "focus": "経緯と事実関係", "summary": "（ダミー要約）事実関係を中心に伝えている。", "evidence": [1]},
                    {"source": "サンプル新聞A", "focus": "経済への影響", "summary": "（ダミー要約）経済面への影響を中心に伝えている。", "evidence": [2]},
                ],
                "common": ["（ダミー）どの社も発言があった事実は伝えている"],
                "differences": ["（ダミー）事実中心の社と、影響の分析に重きを置く社に分かれる"],
                "insufficient": [],
            },
            ensure_ascii=False,
        )


def make_llm() -> LLM:
    provider = (os.getenv("LLM_PROVIDER") or "anthropic").lower()
    if provider == "mock":
        return MockLLM()
    if provider == "openai":
        return OpenAILLM(os.getenv("LLM_MODEL") or "gpt-4o-mini")
    if provider == "anthropic":
        return AnthropicLLM(os.getenv("LLM_MODEL") or "claude-sonnet-5-5")
    raise LLMError(f"LLM_PROVIDER が不明です: {provider}")
