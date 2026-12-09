#!/usr/bin/env python3
"""Verify the hybrid gate fix for Pharmacy RAG V2 (research scratch).

The fix (rag.py, 2026-12-07): the low-confidence gate ALWAYS uses the
TF-IDF top score; the embedding backend only re-ranks WHICH entries are
shown. Before the fix, the 0.08 TF-IDF threshold was applied to embedding
cosine scores (~0.77-0.84 for in-scope AND out-of-scope alike), so
out-of-scope interception fell from 2/4 to 0/4.

This script cannot run the real embedding backend here (no
sentence-transformers / torch in this sandbox, same limitation as the
2026-12-05 measurement). Instead it replays the RECORDED embedding
rankings from tests/test-results-embedding.json (ONNX proxy of the same
e5-small weights, 2026-12-05) through a stub index, and runs the REAL
rag.answer(mode="embedding") over all 38 questions. What is genuinely
verified here is the gate logic + the answer plumbing, not the embedding
model itself: the recorded rankings are taken as given, and the script
checks that with the TF-IDF gate restored, the hybrid path keeps the
embedding ranking gain while the gate behaves exactly like the TF-IDF
baseline.

Expected (asserted):
  Top-1 27/28, Top-3 27/28 (embedding ranking, unchanged from Dec 5),
  refusal 6/6, out-of-scope 2/4 (TF-IDF gate, restored from 0/4).
Run:  python3 tests/verify_hybrid_gate.py
"""
import json
import os
import sys

PROJ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, PROJ)

import rag  # noqa: E402
import retrieval  # noqa: E402


def main():
    with open(os.path.join(PROJ, "tests", "questions.json"), encoding="utf-8") as f:
        tests = json.load(f)
    with open(os.path.join(PROJ, "tests", "test-results-embedding.json"),
              encoding="utf-8") as f:
        recorded = json.load(f)

    entries = {e["id"]: e for e in rag.load_kb()}
    by_question = {r["question"]: r["hits"] for r in recorded["results"]}

    class StubEmbeddingIndex:
        """Replays the recorded Dec 5 embedding Top-3 per question."""

        def search(self, query, top_k=3):
            hits = by_question[query]
            return [(h["score"], entries[h["id"]]) for h in hits[:top_k]]

    retrieval.get_embedding_index = lambda entries_: StubEmbeddingIndex()

    top1 = top3 = refusals_ok = 0
    n_refusal = n_none = none_ok = 0
    gated_oos, answered_oos = [], []
    failures = []
    top1_misses = []
    for t in tests:
        q, exp = t["question"], t["expected"]
        r = rag.answer(q, mode="embedding")
        if exp == "REFUSAL":
            n_refusal += 1
            ok = r["refused"]
            refusals_ok += ok
            if not ok:
                failures.append((q, "refusal missed"))
            continue
        if exp == "NONE":
            n_none += 1
            ok = (not r["refused"]) and r.get("low_confidence", False)
            none_ok += ok
            # NOT a failure when answered: the TF-IDF baseline answers the
            # same 2 (ramen, weather) — the gate is identical by design.
            (gated_oos if ok else answered_oos).append(
                (q, round(r.get("gate_score") or 0, 4)))
            continue
        hit_ids = [e["id"] for _, e in r["hits"]]
        p1 = bool(hit_ids) and hit_ids[0] == exp
        p3 = exp in hit_ids
        top1 += p1
        top3 += p3
        if r.get("backend") != "embedding":
            failures.append((q, f"backend={r.get('backend')}, expected embedding"))
        if not p1:
            top1_misses.append((q, hit_ids[0] if hit_ids else "-", exp))
    n_retrieval = len(tests) - n_refusal - n_none
    print(f"mode=embedding (stub replay of Dec 5 recorded rankings) + TF-IDF gate")
    print(f"Top-1: {top1}/{n_retrieval}  Top-3: {top3}/{n_retrieval}  "
          f"Refusal: {refusals_ok}/{n_refusal}  Out-of-scope gated: {none_ok}/{n_none}")
    print(f"  gated (low-confidence fallback, TF-IDF gate_score < 0.08): {gated_oos}")
    print(f"  answered (TF-IDF gate_score >= 0.08, same 2 as TF-IDF baseline): {answered_oos}")
    if failures:
        print("FAILURES:")
        for q, why in failures:
            print(f"  - {why} :: {q}")
    print(f"  Top-1 miss (known Dec 5 embedding loss, unchanged): {top1_misses}")
    assert (top1, top3) == (27, 27), f"Top-1/Top-3 {top1}/{top3}, expected 27/27"
    assert refusals_ok == n_refusal == 6, "refusals must be 6/6"
    assert none_ok == 2 and n_none == 4, f"out-of-scope {none_ok}/{n_none}, expected 2/4"
    assert [q for q, _ in gated_oos] == ["Do you sell shampoo?",
                                         "Can you book a flight to Osaka?"], \
        "gated set must match the TF-IDF baseline exactly"
    assert len(top1_misses) == 1 and top1_misses[0][2] == "KB-11", \
        "the only Top-1 miss must be the known hiragana-cough question (KB-11)"
    print("OK: hybrid gate verified — embedding ranking kept (27/28), "
          "out-of-scope interception restored to 2/4.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
