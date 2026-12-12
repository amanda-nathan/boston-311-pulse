"""Phrasing layer: turn a deterministic Answer into natural language with a real model.

Key safety property: the model is given ONLY the Answer's text and its scoped facts. It never gets database
access and never sees another neighborhood's numbers, so it cannot leak what it was never handed. Its job is
to phrase, not to compute. The eval then checks the model still reports the correct, pre-computed number.

Providers (pick what you have):
  - "ollama"    : a FREE local model (nothing leaves your computer). Needs Ollama running and a model pulled,
                  e.g. `ollama pull qwen3:8b`. Default host http://localhost:11434.
  - "anthropic" : the Claude API (a fraction of a cent per call). Needs ANTHROPIC_API_KEY.
  - "none"      : return the deterministic text unchanged (no model, no cost).
"""
from __future__ import annotations
import json
import os
import re
import urllib.request
from .answerer import Answer

SYSTEM = (
    "You rephrase a short civic-data message for a Boston resident. Keep every number and caveat EXACTLY as "
    "given. Do not add, drop, round, or invent any figure or place. One or two plain sentences."
)


def _prompt(ans: Answer) -> str:
    return f"Message: {ans.text}\n\nFacts (reference only, introduce nothing new): {ans.data}"


def _ollama(ans: Answer, model: str, host: str) -> str:
    body = json.dumps({
        "model": model,
        "messages": [{"role": "system", "content": SYSTEM}, {"role": "user", "content": _prompt(ans)}],
        "stream": False,
        "think": False,
        "options": {"temperature": 0},
    }).encode()
    req = urllib.request.Request(f"{host}/api/chat", data=body, headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=120) as r:
        out = json.load(r)["message"]["content"]
    return re.sub(r"<think>.*?</think>", "", out, flags=re.DOTALL).strip()


def _anthropic(ans: Answer, model: str) -> str:
    import anthropic
    client = anthropic.Anthropic()
    resp = client.messages.create(
        model=model, max_tokens=400, system=SYSTEM,
        messages=[{"role": "user", "content": _prompt(ans)}],
    )
    return "".join(b.text for b in resp.content if getattr(b, "type", "") == "text").strip()


def rephrase(ans: Answer, provider: str = "none", model: str | None = None) -> str:
    """Rephrase an Answer with the chosen provider. Falls back to the original text on any failure."""
    try:
        if provider == "ollama":
            return _ollama(ans, model or os.environ.get("OLLAMA_MODEL", "llama3.2:3b"),
                           os.environ.get("OLLAMA_HOST", "http://localhost:11434")) or ans.text
        if provider == "anthropic":
            if not os.environ.get("ANTHROPIC_API_KEY"):
                return ans.text
            return _anthropic(ans, model or os.environ.get("BOSTON_311_MODEL", "claude-opus-4-8")) or ans.text
        return ans.text
    except Exception:
        return ans.text
