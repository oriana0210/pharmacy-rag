#!/usr/bin/env python3
"""Machine translation of official PMDA insert text — Pharmacy Guide
Japan (2026-12-10).

Purpose: when the UI language is English or Chinese, the Japanese
official package-insert text shown on product cards is machine
translated so foreign users can read it. The translation is ALWAYS
displayed together with the Japanese original and a "machine
translation — for reference only" notice (the wording lives in
i18n_ui.py); the Japanese PMDA text remains authoritative. This module
only ever translates official text that is already in the product
records — it creates no medical content.

Design:
  - Pure standard library (urllib), same discipline as llm_answer.py.
  - Provider chain, tried in order, all free / no API key:
      1. Microsoft Edge translator (edge.microsoft.com auth +
         api-edge.cognitive.microsofttranslator.com)
      2. MyMemory (api.mymemory.translated.net)
      3. Google Translate gtx endpoint (translate.googleapis.com)
  - Long texts are chunked at ~450 characters on sentence boundaries
    (some providers reject long inputs).
  - Results are cached in memory, keyed by (text, target).
  - Failure contract: translate_text() returns None when every
    provider fails. It NEVER raises and NEVER invents a translation;
    the caller falls back to showing the Japanese original with an
    "translation unavailable" notice.

Usage:
    from translate import translate_text
    translate_text("頭痛・発熱に", "en")   # -> str or None
"""
import json
import re
import urllib.parse
import urllib.request

SOURCE_LANG = "ja"
_TARGETS = {"en": {"edge": "en", "mymemory": "en", "google": "en"},
            "zh": {"edge": "zh-Hans", "mymemory": "zh-CN", "google": "zh-CN"}}

CHUNK_LIMIT = 450
DEFAULT_TIMEOUT = 8

_UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
       "(KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36 Edg/120.0.0.0")

_CACHE = {}
_EDGE_TOKEN = None


def _http(url, data=None, headers=None, timeout=DEFAULT_TIMEOUT):
    req = urllib.request.Request(url, data=data, headers=headers or {})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.read().decode("utf-8", errors="replace")


# --- Providers: each takes (chunk_text, target) and returns the -------
# --- translated chunk, or raises on any failure. ----------------------

def _edge_token(timeout):
    global _EDGE_TOKEN
    if _EDGE_TOKEN:
        return _EDGE_TOKEN
    token = _http("https://edge.microsoft.com/translate/auth",
                  headers={"User-Agent": _UA}, timeout=timeout).strip()
    if not token:
        raise ValueError("empty edge auth token")
    _EDGE_TOKEN = token
    return token


def _translate_edge(text, target, timeout=DEFAULT_TIMEOUT):
    token = _edge_token(timeout)
    to = _TARGETS[target]["edge"]
    url = ("https://api-edge.cognitive.microsofttranslator.com/translate"
           f"?from={SOURCE_LANG}&to={to}&api-version=3.0")
    body = json.dumps([{"Text": text}]).encode("utf-8")
    out = _http(url, data=body, timeout=timeout, headers={
        "Authorization": f"Bearer {token}",
        "Content-Type": "application/json",
        "User-Agent": _UA,
    })
    data = json.loads(out)
    return data[0]["translations"][0]["text"]


def _translate_mymemory(text, target, timeout=DEFAULT_TIMEOUT):
    langpair = f"{SOURCE_LANG}|{_TARGETS[target]['mymemory']}"
    url = ("https://api.mymemory.translated.net/get?"
           + urllib.parse.urlencode({"q": text, "langpair": langpair}))
    out = _http(url, headers={"User-Agent": _UA}, timeout=timeout)
    data = json.loads(out)
    translated = (data.get("responseData") or {}).get("translatedText")
    if not translated:
        raise ValueError("mymemory returned no translation")
    return translated


def _translate_google(text, target, timeout=DEFAULT_TIMEOUT):
    tl = _TARGETS[target]["google"]
    url = ("https://translate.googleapis.com/translate_a/single?"
           + urllib.parse.urlencode({
               "client": "gtx", "sl": SOURCE_LANG, "tl": tl,
               "dt": "t", "q": text}))
    out = _http(url, headers={"User-Agent": _UA}, timeout=timeout)
    data = json.loads(out)
    segments = data[0] or []
    translated = "".join(seg[0] for seg in segments if seg and seg[0])
    if not translated:
        raise ValueError("google gtx returned no translation")
    return translated


# Provider chain, in the order they are tried.
PROVIDERS = [
    ("edge", _translate_edge),
    ("mymemory", _translate_mymemory),
    ("google", _translate_google),
]


# --- Chunking -----------------------------------------------------------

_SENTENCE_RE = re.compile(r"[^。．.!?！？\n]+[。．.!?！？]*\s*|\n+")


def chunk_text(text, limit=CHUNK_LIMIT):
    """Split ``text`` into chunks of at most ~``limit`` characters,
    breaking on sentence boundaries where possible. A single sentence
    longer than the limit is hard-split. Joining the chunks with ""
    reproduces the original text."""
    if len(text) <= limit:
        return [text]
    pieces = _SENTENCE_RE.findall(text)
    if not pieces or "".join(pieces) != text:
        pieces = [text]
    chunks, current = [], ""
    for piece in pieces:
        while len(piece) > limit:
            if current:
                chunks.append(current)
                current = ""
            chunks.append(piece[:limit])
            piece = piece[limit:]
        if len(current) + len(piece) > limit and current:
            chunks.append(current)
            current = piece
        else:
            current += piece
    if current:
        chunks.append(current)
    return chunks


# --- Public API ----------------------------------------------------------

def _translate_chunk(chunk, target, timeout):
    for _name, fn in PROVIDERS:
        try:
            result = fn(chunk, target, timeout=timeout)
        except Exception:
            continue
        if result:
            return result
    return None


def translate_text(text, target, timeout=DEFAULT_TIMEOUT):
    """Translate Japanese ``text`` into ``target`` ("en" or "zh").

    Returns the translated string, or None when every provider fails.
    Never raises. Empty/whitespace input is returned unchanged.
    Successful results are cached in memory by (text, target).
    """
    if target not in _TARGETS:
        return None
    if not text or not text.strip():
        return text
    key = (text, target)
    if key in _CACHE:
        return _CACHE[key]
    parts = []
    for chunk in chunk_text(text):
        translated = _translate_chunk(chunk, target, timeout)
        if translated is None:
            return None
        parts.append(translated)
    result = "".join(parts)
    _CACHE[key] = result
    return result


def clear_cache():
    _CACHE.clear()
