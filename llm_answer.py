#!/usr/bin/env python3
"""Gated LLM (Large Language Model) generation layer — V2, optional.

Safety order is enforced in code, not in the prompt:
  0. triage.check() runs first inside rag.answer(): EMERGENCY/URGENT
     symptom red flags return before everything else (see triage.py).
  1. rag.answer() runs first: refusal gate, retrieval, and the 0.08
     low-confidence threshold all happen BEFORE any network call.
  2. Refused or low-confidence results are returned extractive, unchanged;
     the LLM is never asked to decide whether to refuse.
  3. Only with a key present, and only with the retrieved Top-3 entries as
     context, an OpenAI-compatible chat API is called via stdlib urllib
     (no new required dependency). Any failure / missing citation falls
     back to the extractive answer unchanged.

The API key is read from OPENAI_API_KEY or LLM_API_KEY and is never
logged or included in any return value.
"""
import json
import os
import re
import urllib.error
import urllib.request

from rag import answer as _extractive_answer

DEFAULT_BASE_URL = "https://api.openai.com/v1"
DEFAULT_MODEL = "gpt-4o-mini"

SYSTEM_PROMPT = (
    "You answer pharmacy questions using ONLY the context entries provided. "
    "Rules: answer solely from the context; cite every claim with its entry "
    "id in the form [KB-xx]; if the context does not cover the question, say "
    "so and advise consulting a pharmacist; never give a personal diagnosis "
    "or a dosage recommendation; reply in the language of the question."
)


def llm_configured():
    return bool(os.environ.get("OPENAI_API_KEY") or os.environ.get("LLM_API_KEY"))


def _call_chat_api(question, hits):
    key = os.environ.get("OPENAI_API_KEY") or os.environ.get("LLM_API_KEY")
    base = (os.environ.get("LLM_BASE_URL") or os.environ.get("OPENAI_BASE_URL")
            or DEFAULT_BASE_URL).rstrip("/")
    model = os.environ.get("LLM_MODEL", DEFAULT_MODEL)
    context = "\n\n".join(
        f"[{e['id']}] {e['title']}\n{e['content']}" for _, e in hits
    )
    payload = {
        "model": model,
        "messages": [
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user",
             "content": f"Context:\n{context}\n\nQuestion: {question}"},
        ],
        "temperature": 0,
    }
    req = urllib.request.Request(
        f"{base}/chat/completions",
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json",
                 "Authorization": f"Bearer {key}"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=20) as resp:  # noqa: S310 (fixed API base)
        data = json.loads(resp.read().decode("utf-8"))
    return data["choices"][0]["message"]["content"].strip()


def answer_with_llm(question, top_k=3, mode="tfidf"):
    """Full pipeline: gates (in rag.answer) -> optional LLM rewrite.

    Return contract matches rag.answer() plus {'llm_used': bool}.
    """
    result = _extractive_answer(question, top_k=top_k, mode=mode)
    result = dict(result, llm_used=False)
    if (result.get("triage") or {}).get("level") in ("EMERGENCY", "URGENT"):
        return result  # triage decided first — no drug info, no API call
    if result.get("refused") or result.get("low_confidence"):
        return result  # gates already decided — never delegate to the LLM
    if not llm_configured() or not result.get("hits"):
        return result
    try:
        text = _call_chat_api(question, result["hits"])
    except Exception:
        return result  # network/API failure: extractive fallback, unchanged
    if not text or not re.search(r"\[KB-\d+\]", text):
        return result  # citation contract violated: do not trust it
    cites = ", ".join(f"{e['id']}『{e['title']}』" for _, e in result["hits"])
    result["text"] = f"{text}\n\n出典 / Sources: {cites}"
    result["llm_used"] = True
    return result
