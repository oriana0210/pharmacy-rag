#!/usr/bin/env python3
"""Unit tests for translate.py — provider responses are MOCKED, no
network is touched.

Covers: provider fallback order, cache hit, total failure returns None
(never raises, never fabricates), sentence-boundary chunking, and the
empty/invalid-target edge cases.

Run:  python3 -m unittest tests.test_translate -v
  or: python3 tests/test_translate.py
"""
import os
import sys
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import translate  # noqa: E402


def _provider(name, fn):
    return (name, fn)


class TranslateTextTests(unittest.TestCase):
    def setUp(self):
        translate.clear_cache()
        self._orig_providers = translate.PROVIDERS

    def tearDown(self):
        translate.PROVIDERS = self._orig_providers
        translate.clear_cache()

    def test_fallback_order_first_success_wins(self):
        calls = []

        def fail(text, target, timeout=8):
            calls.append("fail")
            raise RuntimeError("provider down")

        def ok(text, target, timeout=8):
            calls.append("ok")
            return "TRANSLATED"

        def never(text, target, timeout=8):
            calls.append("never")
            return "SHOULD NOT BE USED"

        translate.PROVIDERS = [_provider("fail", fail),
                               _provider("ok", ok),
                               _provider("never", never)]
        result = translate.translate_text("頭痛に効く", "en")
        self.assertEqual(result, "TRANSLATED")
        self.assertEqual(calls, ["fail", "ok"])

    def test_all_providers_fail_returns_none(self):
        def fail(text, target, timeout=8):
            raise RuntimeError("provider down")

        translate.PROVIDERS = [_provider("a", fail), _provider("b", fail)]
        self.assertIsNone(translate.translate_text("頭痛に効く", "zh"))

    def test_provider_returning_empty_counts_as_failure(self):
        def empty(text, target, timeout=8):
            return ""

        def ok(text, target, timeout=8):
            return "OK"

        translate.PROVIDERS = [_provider("empty", empty),
                               _provider("ok", ok)]
        self.assertEqual(translate.translate_text("発熱", "en"), "OK")

    def test_cache_hit_avoids_second_provider_call(self):
        calls = []

        def ok(text, target, timeout=8):
            calls.append(text)
            return "CACHED"

        translate.PROVIDERS = [_provider("ok", ok)]
        first = translate.translate_text("咳止め", "en")
        second = translate.translate_text("咳止め", "en")
        self.assertEqual(first, "CACHED")
        self.assertEqual(second, "CACHED")
        self.assertEqual(len(calls), 1)
        # A different target language is a different cache entry.
        translate.translate_text("咳止め", "zh")
        self.assertEqual(len(calls), 2)

    def test_failure_is_not_cached(self):
        state = {"down": True}

        def flaky(text, target, timeout=8):
            if state["down"]:
                raise RuntimeError("down")
            return "RECOVERED"

        translate.PROVIDERS = [_provider("flaky", flaky)]
        self.assertIsNone(translate.translate_text("発熱", "en"))
        state["down"] = False
        self.assertEqual(translate.translate_text("発熱", "en"), "RECOVERED")

    def test_empty_text_returned_unchanged(self):
        translate.PROVIDERS = []
        self.assertEqual(translate.translate_text("", "en"), "")
        self.assertEqual(translate.translate_text("   ", "zh"), "   ")

    def test_invalid_target_returns_none(self):
        translate.PROVIDERS = []
        self.assertIsNone(translate.translate_text("発熱", "fr"))
        self.assertIsNone(translate.translate_text("発熱", "jp"))


class ChunkTextTests(unittest.TestCase):
    def test_short_text_single_chunk(self):
        self.assertEqual(translate.chunk_text("頭痛。"), ["頭痛。"])

    def test_chunks_respect_limit_and_reassemble(self):
        sentence = "これはテストの文です。"  # 11 chars
        text = sentence * 60  # 660 chars > 450 limit
        chunks = translate.chunk_text(text)
        self.assertGreater(len(chunks), 1)
        self.assertTrue(all(len(c) <= translate.CHUNK_LIMIT for c in chunks))
        self.assertEqual("".join(chunks), text)

    def test_long_text_translated_chunk_by_chunk(self):
        sentence = "頭痛と発熱があります。"
        text = sentence * 50  # > 450 chars
        seen_lengths = []

        def echo(text, target, timeout=8):
            seen_lengths.append(len(text))
            return f"<{text}>"

        orig = translate.PROVIDERS
        translate.PROVIDERS = [_provider("echo", echo)]
        translate.clear_cache()
        try:
            result = translate.translate_text(text, "en")
        finally:
            translate.PROVIDERS = orig
            translate.clear_cache()
        self.assertGreater(len(seen_lengths), 1)
        self.assertTrue(all(n <= translate.CHUNK_LIMIT for n in seen_lengths))
        self.assertEqual(result.count("<"), len(seen_lengths))

    def test_single_overlong_sentence_is_hard_split(self):
        text = "あ" * 1000  # no sentence boundary at all
        chunks = translate.chunk_text(text)
        self.assertTrue(all(len(c) <= translate.CHUNK_LIMIT for c in chunks))
        self.assertEqual("".join(chunks), text)


class ProviderShapeTests(unittest.TestCase):
    """The real provider functions parse provider JSON correctly
    (transport mocked at the _http layer)."""

    def setUp(self):
        translate.clear_cache()
        translate._EDGE_TOKEN = None

    def tearDown(self):
        translate._EDGE_TOKEN = None

    def test_edge_parsing(self):
        def fake_http(url, data=None, headers=None, timeout=8):
            if url.endswith("/translate/auth"):
                return "fake-jwt-token"
            return '[{"translations": [{"text": "for headaches"}]}]'

        with mock.patch.object(translate, "_http", fake_http):
            self.assertEqual(
                translate._translate_edge("頭痛に", "en"), "for headaches")

    def test_mymemory_parsing(self):
        def fake_http(url, data=None, headers=None, timeout=8):
            self.assertIn("langpair=ja%7Czh-CN", url)
            return '{"responseData": {"translatedText": "用于头痛"}}'

        with mock.patch.object(translate, "_http", fake_http):
            self.assertEqual(
                translate._translate_mymemory("頭痛に", "zh"), "用于头痛")

    def test_google_gtx_parsing(self):
        def fake_http(url, data=None, headers=None, timeout=8):
            return '[[["For fever", "発熱に", null, null]], null, "ja"]'

        with mock.patch.object(translate, "_http", fake_http):
            self.assertEqual(
                translate._translate_google("発熱に", "en"), "For fever")

    def test_provider_chain_order_is_edge_mymemory_google(self):
        names = [name for name, _fn in translate.PROVIDERS]
        self.assertEqual(names, ["edge", "mymemory", "google"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
