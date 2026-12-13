"""Minimal Gemini REST client with bounded retries and JSON-only output.

Uses httpx directly (no extra dependency). The API key travels in a header, never in
the URL, and error messages never include response bodies.
"""

from __future__ import annotations

import asyncio
import json
import logging
from typing import Any

import httpx

logger = logging.getLogger(__name__)

GEMINI_BASE_URL = "https://generativelanguage.googleapis.com/v1beta"
_RETRY_STATUSES = frozenset({429, 500, 502, 503, 504})
_MAX_BACKOFF_SECONDS = 8.0


class GeminiError(Exception):
    """Raised when the model call fails after bounded retries or returns unusable output."""


def _extract_json(text: str) -> dict[str, Any]:
    cleaned = text.strip()
    if cleaned.startswith("```"):
        cleaned = cleaned.strip("`").strip()
        if cleaned.lower().startswith("json"):
            cleaned = cleaned[4:].strip()
    try:
        data = json.loads(cleaned)
    except (ValueError, RecursionError) as exc:
        start, end = cleaned.find("{"), cleaned.rfind("}")
        if start != -1 and end > start:
            try:
                data = json.loads(cleaned[start : end + 1])
            except (ValueError, RecursionError) as inner_exc:
                raise GeminiError("Model did not return valid JSON.") from inner_exc
        else:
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
        max_retries: int = 4,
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
                delay = min(_MAX_BACKOFF_SECONDS, self._backoff * (2**attempt))
                await asyncio.sleep(delay)
        logger.warning("Gemini request failed (%s) for model=%s", last_error, self._model)
        raise GeminiError(f"Gemini request failed: {last_error}")

    @staticmethod
    def _parse(response: httpx.Response) -> dict[str, Any]:
        try:
            payload = response.json()
            parts = payload["candidates"][0]["content"]["parts"]
            if not isinstance(parts, list) or not parts:
                raise ValueError("empty parts")
            # Skip thinking parts emitted by reasoning-capable Gemini models when present.
            chosen = next(
                (
                    p
                    for p in parts
                    if isinstance(p, dict)
                    and not p.get("thought")
                    and isinstance(p.get("text"), str)
                ),
                None,
            )
            if chosen is None:
                chosen = next(
                    (p for p in parts if isinstance(p, dict) and isinstance(p.get("text"), str)),
                    None,
                )
            if chosen is None:
                raise ValueError("no text part")
            text = chosen["text"]
        except (KeyError, IndexError, TypeError, ValueError) as exc:
            raise GeminiError("Gemini response had an unexpected shape.") from exc
        if not isinstance(text, str):
            raise GeminiError("Gemini response text was not a string.")
        return _extract_json(text)
