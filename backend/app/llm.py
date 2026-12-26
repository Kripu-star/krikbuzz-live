"""Talks to AI models. If one is down, slow or out of free requests, the next one is tried."""

import logging
import os
import time
from collections.abc import Callable
from dataclasses import dataclass

import httpx

log = logging.getLogger("uvicorn.error")

GROQ_API_KEY = os.environ.get("GROQ_API_KEY", "")
GEMINI_API_KEY = os.environ.get("GEMINI_API_KEY", "")
REST_AFTER_LIMIT = 60  # seconds to leave a model alone when it says we've asked too often


class NoModelAvailable(Exception):
    """Every model failed. Callers must have a plan for this."""


@dataclass(frozen=True)
class Model:
    provider: str  # "groq" | "gemini"
    name: str


resting_until: dict[Model, float] = {}
client = httpx.AsyncClient()


async def ask_model(model: Model, system: str, user: str, max_tokens: int, timeout: float) -> str:
    """One request to one model. Raises if anything at all goes wrong."""
    if model.provider == "groq":
        response = await client.post(
            "https://api.groq.com/openai/v1/chat/completions",
            headers={"Authorization": f"Bearer {GROQ_API_KEY}"},
            json={
                "model": model.name,
                "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}],
                "max_completion_tokens": max_tokens, "temperature": 0.2, "reasoning_effort": "low",
            },
            timeout=timeout,
        )
        response.raise_for_status()
        return response.json()["choices"][0]["message"]["content"]

    response = await client.post(
        f"https://generativelanguage.googleapis.com/v1beta/models/{model.name}:generateContent",
        headers={"x-goog-api-key": GEMINI_API_KEY},
        json={
            "systemInstruction": {"parts": [{"text": system}]},
            "contents": [{"role": "user", "parts": [{"text": user}]}],
            "generationConfig": {"maxOutputTokens": max_tokens, "temperature": 0.2},
        },
        timeout=timeout,
    )
    response.raise_for_status()
    return response.json()["candidates"][0]["content"]["parts"][0]["text"]


async def complete[T](
    models: list[Model], system: str, user: str, parse: Callable[[str], T], max_tokens: int = 400, timeout: float = 4,
) -> T:
    """The first good answer, passed through `parse`. An answer `parse` rejects counts as a failure."""
    for model in models:
        key = GROQ_API_KEY if model.provider == "groq" else GEMINI_API_KEY
        if not key or resting_until.get(model, 0) > time.monotonic():
            continue
        try:
            return parse(await ask_model(model, system, user, max_tokens, timeout))
        except httpx.HTTPStatusError as error:
            status = error.response.status_code
            log.warning("AI model %s answered %s", model.name, status)
            if status == 429:
                resting_until[model] = time.monotonic() + REST_AFTER_LIMIT
        except (httpx.HTTPError, ValueError, KeyError, IndexError, TypeError) as error:
            log.warning("AI model %s failed: %s", model.name, type(error).__name__)
    raise NoModelAvailable
