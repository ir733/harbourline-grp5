"""Calls OpenRouter's chat completions API.

OpenRouter is compatible with the OpenAI API, so this module uses the
OpenAI Python SDK with OpenRouter's base URL.
"""

from __future__ import annotations

import json
import os
import time
from dataclasses import dataclass
from datetime import datetime, timezone

from dotenv import load_dotenv
from openai import APIStatusError, OpenAI

from config import APP_TITLE, LOG_DIR, MAX_TOKENS, MODEL_ID, OPENROUTER_BASE_URL, TEMPERATURE

load_dotenv()

_client: OpenAI | None = None


@dataclass
class ChatResult:
    text: str
    model: str
    latency_s: float
    prompt_tokens: int | None
    completion_tokens: int | None
    cost: float | None  # in OpenRouter credits, as reported in the response


def get_client() -> OpenAI:
    global _client
    if _client is None:
        api_key = os.getenv("OPENROUTER_API_KEY")
        if not api_key:
            raise RuntimeError(
                "OPENROUTER_API_KEY is not set. Copy .env.example to .env and add your key."
            )
        _client = OpenAI(base_url=OPENROUTER_BASE_URL, api_key=api_key)
    return _client


def chat(
    messages: list[dict],
    model: str | None = None,
    temperature: float | None = None,
    max_tokens: int | None = None,
) -> ChatResult:
    """Send a list of chat messages and return the reply with timing, tokens and cost."""
    model = model or MODEL_ID
    if not model:
        raise RuntimeError("No model set. Add the approved model ID to MODEL_ID in config.py.")

    start = time.perf_counter()
    try:
        response = get_client().chat.completions.create(
            model=model,
            messages=messages,
            temperature=TEMPERATURE if temperature is None else temperature,
            max_tokens=MAX_TOKENS if max_tokens is None else max_tokens,
            extra_headers={"X-OpenRouter-Title": APP_TITLE},
        )
    except APIStatusError as error:
        if error.status_code in (402, 403):
            raise RuntimeError(
                "OpenRouter refused the request. The key's credit limit may be used up, "
                "or the account has no credit left. Check with scripts/check_connection.py."
            ) from error
        raise
    latency_s = time.perf_counter() - start

    usage = response.usage
    result = ChatResult(
        text=response.choices[0].message.content or "",
        model=response.model,
        latency_s=round(latency_s, 3),
        prompt_tokens=getattr(usage, "prompt_tokens", None),
        completion_tokens=getattr(usage, "completion_tokens", None),
        cost=getattr(usage, "cost", None),
    )

    _log_call(result)
    return result


def _log_call(result: ChatResult) -> None:
    """Append privacy-safe call metadata to LOG_DIR/calls.jsonl.

    Logs timing, token counts and cost only. Question text, answer text and
    adviser identity are intentionally excluded to meet DPO and union
    requirements.
    """
    LOG_DIR.mkdir(parents=True, exist_ok=True)
    entry = {
        "timestamp_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "model": result.model,
        "latency_s": result.latency_s,
        "prompt_tokens": result.prompt_tokens,
        "completion_tokens": result.completion_tokens,
        "cost": result.cost,
    }
    log_path = LOG_DIR / "calls.jsonl"
    with log_path.open("a", encoding="utf-8") as f:
        f.write(json.dumps(entry) + "\n")
