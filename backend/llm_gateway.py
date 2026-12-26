"""
LLM gateway: the only place in the backend that talks to an AI model.

Why one gateway:
  - Each agent role gets the model that fits its job (see ROLE_MODELS).
  - Model choice can be changed with an environment variable, no code edits.
  - Every call runs through the "verdikt" OpenCode agent, which has no tools,
    so text inside a client's document can never make the model run commands
    or touch files.
  - Errors are raised, never hidden. Callers must fail closed (needs review),
    never invent an answer.

Model choices are a starting point. The eval harness decides the final ones.
Prices are USD per million tokens (input / output) on OpenCode Go, Nov 2026.
"""
from __future__ import annotations

import json
import os
import time
import urllib.error
import urllib.request

OPENCODE_URL = os.getenv("OPENCODE_URL", "http://localhost:4096")
OPENCODE_AGENT = "verdikt"  # defined in opencode.json: no tools

# role -> "provider/model"
ROLE_MODELS: dict[str, str] = {
    # Talks to clients. Needs to be warm, follow rules, and be cheap. ($0.10 / $0.50)
    "intake": "opencode-go/claude-haiku-5-5",
    "followup": "opencode-go/claude-haiku-5-5",
    # Reads document images. Needs vision and careful reading. ($0.40 / $1.60)
    "doc_quality": "opencode-go/qwen3.7-plus",
    # Compares facts across documents. Needs careful reasoning. ($0.66 / $1.98)
    "cross_match": "opencode-go/deepseek-v4-pro",
    # Legal reasoning with citations over long sources. ($0.66 / $1.98)
    "strategy": "opencode-go/deepseek-v4-pro",
    # Chooses which stored passages answer a legal search; never writes law. ($0.10 / $0.50)
    "research": "opencode-go/claude-haiku-5-5",
    # Strict reviewer. A different model family from the strategy writer,
    # so it does not share the same blind spots. ($0.40 / $1.60)
    "red_team": "opencode-go/qwen3.7-plus",
}


class LLMError(RuntimeError):
    """The model call failed or returned nothing. Callers must fail closed."""


def model_for(role: str) -> tuple[str, str]:
    """Return (provider_id, model_id). Override with VERDIKT_MODEL_<ROLE>=provider/model."""
    if role not in ROLE_MODELS:
        raise ValueError(f"Unknown LLM role: {role!r}")
    value = os.getenv(f"VERDIKT_MODEL_{role.upper()}", ROLE_MODELS[role])
    provider, _, model = value.partition("/")
    if not model:
        raise ValueError(f"Model for role {role!r} must look like provider/model, got {value!r}")
    return provider, model


def _request(method: str, path: str, body: dict | None, timeout: float):
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(
        OPENCODE_URL + path, data=data, method=method,
        headers={"Content-Type": "application/json"},
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        raw = resp.read()
    return json.loads(raw) if raw else None


def ask(
    role: str,
    prompt: str,
    images_b64: list[str] | None = None,
    timeout: float = 120.0,
    retries: int = 1,
) -> str:
    """Send one prompt (plus optional JPEG images as base64) and return the reply text.

    Raises LLMError if every attempt fails or the reply is empty.
    """
    provider, model = model_for(role)
    parts: list[dict] = [{"type": "text", "text": prompt}]
    for img in images_b64 or []:
        parts.append({"type": "file", "mime": "image/jpeg", "url": f"data:image/jpeg;base64,{img}"})

    last_error: Exception | None = None
    for attempt in range(retries + 1):
        session_id = None
        try:
            session_id = _request("POST", "/session", {}, timeout=15)["id"]
            reply = _request(
                "POST", f"/session/{session_id}/message",
                {"model": {"providerID": provider, "modelID": model},
                 "agent": OPENCODE_AGENT, "parts": parts},
                timeout=timeout,
            )
            info = (reply or {}).get("info", {})
            if info.get("error"):
                raise LLMError(f"{role}: model error: {json.dumps(info['error'])[:300]}")
            text = "".join(
                p.get("text", "") for p in (reply or {}).get("parts", []) if p.get("type") == "text"
            ).strip()
            if not text:
                raise LLMError(f"{role}: empty reply from {provider}/{model}")
            return text
        except (urllib.error.URLError, TimeoutError, LLMError, KeyError, ValueError) as e:
            # OpenCode keeps a request open when the provider fails (for example a
            # usage limit), so a timeout often means a provider error.
            last_error = e
            print(f"[LLM gateway] {role} via {provider}/{model}, attempt {attempt + 1} failed: {e}")
            if attempt < retries:
                time.sleep(2 * (attempt + 1))
        finally:
            if session_id:
                try:
                    _request("POST", f"/session/{session_id}/abort", {}, timeout=5)
                    _request("DELETE", f"/session/{session_id}", None, timeout=5)
                except Exception:
                    pass
    raise LLMError(f"{role}: all attempts failed: {last_error}")
