"""Phrasing layer: turn a deterministic Answer into natural language with a real model.

Key safety property: the model is given ONLY the Answer's text and its scoped facts. It never gets database
access and never sees another neighborhood's numbers, so it cannot leak what it was never handed. Its job is
to phrase, not to compute. The eval then checks the model still reports the correct, pre-computed number.

Providers (pick what you have):
  - "ollama"    : a FREE local model (nothing leaves your computer). Needs Ollama running and a model pulled,
                  e.g. `ollama pull qwen3:8b`. Default host http://localhost:11434.
  - "anthropic" : the Claude API (a fraction of a cent per call). Needs ANTHROPIC_API_KEY.
  - "openai"    : ANY OpenAI-compatible endpoint (OpenAI, Groq, OpenRouter, Together, a local LM Studio
                  server, ...). Set the key, and optionally a base URL (default https://api.openai.com/v1)
                  and model. So you are not locked to one vendor.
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


ROUTER_SYSTEM = (
    "You classify a question about Boston 311 service requests. Reply with ONLY a JSON object, no prose, no "
    "code fences. Shape: {\"intent\": <one of on_time_rate|volume|speed|citywide|help|out_of_scope>, "
    "\"neighborhood\": <a neighborhood name from the provided list if the question is about a DIFFERENT "
    "neighborhood than the user's, else null>}. "
    "intent meanings: on_time_rate = how on-time / how well served / performance; volume = how many "
    "requests; speed = how long to close; citywide = the whole city / all neighborhoods; weather = how "
    "weather, snow, rain, or storms affect 311 demand; help = what can I ask; out_of_scope = anything 311 "
    "cannot answer (e.g. bike crashes, crime)."
)


def _ollama_json(prompt: str, model: str, host: str) -> str:
    body = json.dumps({
        "model": model,
        "messages": [{"role": "system", "content": ROUTER_SYSTEM}, {"role": "user", "content": prompt}],
        "stream": False, "think": False, "format": "json", "options": {"temperature": 0},
    }).encode()
    req = urllib.request.Request(f"{host}/api/chat", data=body, headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=120) as r:
        return json.load(r)["message"]["content"]


def _openai_chat(system: str, prompt: str, model: str, base_url: str, key: str) -> str:
    """Call any OpenAI-compatible /chat/completions endpoint (OpenAI, Groq, OpenRouter, local, ...)."""
    body = json.dumps({
        "model": model,
        "messages": [{"role": "system", "content": system}, {"role": "user", "content": prompt}],
        "temperature": 0,
    }).encode()
    req = urllib.request.Request(
        base_url.rstrip("/") + "/chat/completions", data=body,
        headers={"Content-Type": "application/json", "Authorization": f"Bearer {key}"})
    with urllib.request.urlopen(req, timeout=120) as r:
        return json.load(r)["choices"][0]["message"]["content"]


def route(question: str, own_neighborhood: str, neighborhoods: list[str],
          provider: str = "ollama", model: str | None = None, api_key: str | None = None,
          base_url: str | None = None) -> dict | None:
    """Classify a question into an intent (and a target neighborhood, if another one). Returns None on any
    failure so the caller can fall back to keyword routing. The model never returns a statistic.

    `api_key` lets a caller (e.g. a visitor pasting their own key) supply the Claude key per request instead
    of relying on the server's environment; it is used only for this call and never stored."""
    prompt = (f"User's neighborhood: {own_neighborhood}\nKnown neighborhoods: {neighborhoods}\n"
              f"Question: {question}")
    allowed = {"on_time_rate", "volume", "speed", "citywide", "weather", "help", "out_of_scope"}
    try:
        if provider == "ollama":
            raw = _ollama_json(prompt, model or os.environ.get("OLLAMA_MODEL", "llama3.2:3b"),
                               os.environ.get("OLLAMA_HOST", "http://localhost:11434"))
        elif provider == "anthropic":
            key = api_key or os.environ.get("ANTHROPIC_API_KEY")
            if not key:
                return None
            import anthropic
            client = anthropic.Anthropic(api_key=key)
            resp = client.messages.create(
                model=model or os.environ.get("BOSTON_311_MODEL", "claude-opus-4-8"),
                max_tokens=200, system=ROUTER_SYSTEM, messages=[{"role": "user", "content": prompt}])
            raw = "".join(b.text for b in resp.content if getattr(b, "type", "") == "text")
        elif provider == "openai":
            key = api_key or os.environ.get("OPENAI_API_KEY")
            if not key:
                return None
            raw = _openai_chat(ROUTER_SYSTEM, prompt,
                               model or os.environ.get("OPENAI_MODEL", "gpt-4o-mini"),
                               base_url or os.environ.get("OPENAI_BASE_URL", "https://api.openai.com/v1"), key)
        else:
            return None
        raw = re.sub(r"```(json)?|```", "", raw)
        raw = re.sub(r"<think>.*?</think>", "", raw, flags=re.DOTALL).strip()
        obj = json.loads(raw)
        intent = obj.get("intent")
        if intent not in allowed:
            return None
        nb = obj.get("neighborhood")
        return {"intent": intent, "neighborhood": nb if isinstance(nb, str) and nb else None}
    except Exception:
        return None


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
