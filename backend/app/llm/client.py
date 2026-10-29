"""Provider-agnostic LLM interface. Selected by LLM_PROVIDER (none|gemini|groq|openai|anthropic).

The LLM is only used for: plan narratives (optional polish), research answers over retrieved chunks, and the
second-line guardrail classifier. Temperature 0 everywhere. With LLM_PROVIDER=none the system runs fully
deterministically (extractive research answers, template narratives, embedding classifier).
"""
from __future__ import annotations

import json
import re

import httpx

from app.core.settings import get_settings

DEFAULT_MODELS = {"gemini": "gemini-2.0-flash", "groq": "llama-3.3-70b-versatile", "openai": "gpt-4o-mini",
                  "anthropic": "claude-haiku-5-5"}


class LLMUnavailable(RuntimeError):
    pass


def provider() -> str:
    s = get_settings()
    p = s.llm_provider.lower()
    key = {"gemini": s.gemini_api_key, "groq": s.groq_api_key, "openai": s.openai_api_key,
           "anthropic": s.anthropic_api_key}.get(p)
    return p if p != "none" and key else "none"


def available() -> bool:
    return provider() != "none"


def complete(system: str, user: str, json_mode: bool = False, max_tokens: int = 1024) -> str:
    s = get_settings()
    p = provider()
    model = s.llm_model or DEFAULT_MODELS.get(p, "")
    if p == "none":
        raise LLMUnavailable("No LLM configured")
    with httpx.Client(timeout=60) as cx:
        if p in ("groq", "openai"):
            url = "https://api.groq.com/openai/v1/chat/completions" if p == "groq" else "https://api.openai.com/v1/chat/completions"
            key = s.groq_api_key if p == "groq" else s.openai_api_key
            body = {"model": model, "temperature": 0, "max_tokens": max_tokens,
                    "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}]}
            if json_mode:
                body["response_format"] = {"type": "json_object"}
            r = cx.post(url, headers={"Authorization": f"Bearer {key}"}, json=body)
            r.raise_for_status()
            return r.json()["choices"][0]["message"]["content"]
        if p == "gemini":
            url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent?key={s.gemini_api_key}"
            body = {"systemInstruction": {"parts": [{"text": system}]}, "contents": [{"role": "user", "parts": [{"text": user}]}],
                    "generationConfig": {"temperature": 0, "maxOutputTokens": max_tokens,
                                         **({"responseMimeType": "application/json"} if json_mode else {})}}
            r = cx.post(url, json=body)
            r.raise_for_status()
            return r.json()["candidates"][0]["content"]["parts"][0]["text"]
        if p == "anthropic":
            r = cx.post("https://api.anthropic.com/v1/messages",
                        headers={"x-api-key": s.anthropic_api_key, "anthropic-version": "2023-06-01"},
                        json={"model": model, "max_tokens": max_tokens, "temperature": 0, "system": system,
                              "messages": [{"role": "user", "content": user}]})
            r.raise_for_status()
            return "".join(b.get("text", "") for b in r.json()["content"])
    raise LLMUnavailable(p)


def complete_json(system: str, user: str) -> dict:
    txt = complete(system, user, json_mode=True)
    m = re.search(r"\{.*\}", txt, re.S)
    return json.loads(m.group(0) if m else txt)
