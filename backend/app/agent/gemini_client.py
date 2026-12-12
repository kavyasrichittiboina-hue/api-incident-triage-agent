"""Minimal Gemini REST client with bounded retries and JSON-only output.

Uses httpx directly (no extra dependency). The API key travels in a header, never in
the URL, and error messages never include response bodies.
"""

from __future__ import annotations

import asyncio
import json
from typing import Any

import httpx

GEMINI_BASE_URL = "https://generativelanguage.googleapis.com/v1beta"
_RETRY_STATUSES = frozenset({429, 500, 502, 503, 504})


class GeminiError(Exception):
    """Raised when the model call fails after bounded retries or returns unusable output."""


def _extract_json(text: str) -> dict[str, Any]:
    cleaned = text.strip()
    if cleaned.startswith("```"):
        cleaned = cleaned.strip("`").strip()
        if cleaned.lower().startswith("json"):
            cleaned = cleaned[4:]
    try:
        data = json.loads(cleaned)
    except (ValueError, RecursionError) as exc:
        raise GeminiError("Model did not return valid JSON.") from exc
    if not isinstance(data, dict):
        raise GeminiError("Model JSON output was not an object.")
    return data


class GeminiClient:
    def __init__(
        self,
        *,
        api_key: str,
        model: str,
        transport: httpx.AsyncBaseTransport | None = None,
        timeout_seconds: float = 30.0,
        max_retries: int = 2,
        backoff_seconds: float = 1.0,
    ) -> None:
        self._api_key = api_key
        self._model = model
        self._transport = transport
        self._timeout = timeout_seconds
        self._max_retries = max_retries
        self._backoff = backoff_seconds

    async def generate_json(self, *, system: str, prompt: str) -> dict[str, Any]:
        url = f"{GEMINI_BASE_URL}/models/{self._model}:generateContent"
        body = {
            "systemInstruction": {"parts": [{"text": system}]},
            "contents": [{"role": "user", "parts": [{"text": prompt}]}],
            "generationConfig": {"responseMimeType": "application/json", "temperature": 0.2},
        }
        headers = {"x-goog-api-key": self._api_key, "Content-Type": "application/json"}
        last_error = "unknown error"
        for attempt in range(self._max_retries + 1):
            try:
                async with httpx.AsyncClient(
                    transport=self._transport, timeout=self._timeout
                ) as client:
                    response = await client.post(url, json=body, headers=headers)
            except httpx.TransportError as exc:
                last_error = f"transport error ({type(exc).__name__})"
            else:
                if response.status_code == 200:
                    return self._parse(response)
                last_error = f"HTTP {response.status_code}"
                if response.status_code not in _RETRY_STATUSES:
                    break
            if attempt < self._max_retries:
                await asyncio.sleep(self._backoff * (2**attempt))
        raise GeminiError(f"Gemini request failed: {last_error}")

    @staticmethod
    def _parse(response: httpx.Response) -> dict[str, Any]:
        try:
            payload = response.json()
            text = payload["candidates"][0]["content"]["parts"][0]["text"]
        except (KeyError, IndexError, TypeError, ValueError) as exc:
            raise GeminiError("Gemini response had an unexpected shape.") from exc
        if not isinstance(text, str):
            raise GeminiError("Gemini response text was not a string.")
        return _extract_json(text)
