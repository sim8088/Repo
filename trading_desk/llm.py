"""LLM providers. Every agent calls `ask_json(system, prompt)` and gets a dict back.

Providers:
  gemini  - Google Gemini via google-genai (GEMINI_API_KEY). Default model: $DESK_GEMINI_MODEL or gemini-2.5-flash.
  claude  - Anthropic Claude via the anthropic SDK (ANTHROPIC_API_KEY). Default model: $DESK_CLAUDE_MODEL or claude-opus-5-5.
  mock    - No network, no key. Each agent supplies a rule-based fallback so the full pipeline still runs.
"""

from __future__ import annotations

import json
import os
import re
from typing import Callable

MockFn = Callable[[], dict]


class LLMError(RuntimeError):
    pass


def _extract_json(text: str) -> dict:
    text = text.strip()
    fence = re.search(r"```(?:json)?\s*(.*?)```", text, re.S)
    if fence:
        text = fence.group(1).strip()
    start, end = text.find("{"), text.rfind("}")
    if start == -1 or end == -1:
        raise LLMError(f"model did not return JSON: {text[:200]!r}")
    return json.loads(text[start : end + 1])


class Provider:
    name = "base"
    model = ""

    def ask_text(self, system: str, prompt: str) -> str:
        raise NotImplementedError

    def ask_json(self, system: str, prompt: str, mock: MockFn) -> dict:
        system = system + "\n\nRespond with a single JSON object only. No prose outside the JSON."
        last: Exception | None = None
        for _ in range(2):
            try:
                return _extract_json(self.ask_text(system, prompt))
            except (LLMError, json.JSONDecodeError) as e:
                last = e
        raise LLMError(f"{self.name}: could not get valid JSON after 2 tries: {last}")


class GeminiProvider(Provider):
    name = "gemini"

    def __init__(self, model: str | None = None):
        try:
            from google import genai
            from google.genai import types
        except ImportError as e:  # pragma: no cover
            raise LLMError("install the Gemini SDK: pip install 'ai-trading-desk[gemini]'") from e
        if not (os.getenv("GEMINI_API_KEY") or os.getenv("GOOGLE_API_KEY")):
            raise LLMError("set GEMINI_API_KEY (or use --provider mock)")
        self._client = genai.Client()
        self._types = types
        self.model = model or os.getenv("DESK_GEMINI_MODEL", "gemini-2.5-flash")

    def ask_text(self, system: str, prompt: str) -> str:
        resp = self._client.models.generate_content(
            model=self.model,
            contents=prompt,
            config=self._types.GenerateContentConfig(
                system_instruction=system,
                response_mime_type="application/json",
            ),
        )
        return resp.text or ""


class ClaudeProvider(Provider):
    name = "claude"

    def __init__(self, model: str | None = None):
        try:
            import anthropic
        except ImportError as e:  # pragma: no cover
            raise LLMError("install the Anthropic SDK: pip install 'ai-trading-desk[claude]'") from e
        self._client = anthropic.Anthropic()
        self.model = model or os.getenv("DESK_CLAUDE_MODEL", "claude-opus-5-5")

    def ask_text(self, system: str, prompt: str) -> str:
        resp = self._client.beta.messages.create(
            model=self.model,
            max_tokens=16000,
            system=system,
            messages=[{"role": "user", "content": prompt}],
            output_config={"effort": "medium"},
            # If a safety classifier declines, the API retries on a fallback model in the same call.
            betas=["server-side-fallback-2026-07-01"],
            fallbacks="default",
        )
        if resp.stop_reason == "refusal":
            raise LLMError("Claude declined this request")
        return "".join(b.text for b in resp.content if b.type == "text")


class MockProvider(Provider):
    name = "mock"
    model = "rule-based"

    def ask_json(self, system: str, prompt: str, mock: MockFn) -> dict:
        return mock()


def get_provider(name: str, model: str | None = None) -> Provider:
    name = name.lower()
    if name == "gemini":
        return GeminiProvider(model)
    if name in ("claude", "anthropic"):
        return ClaudeProvider(model)
    if name == "mock":
        return MockProvider()
    raise LLMError(f"unknown provider {name!r} (choose gemini, claude or mock)")
