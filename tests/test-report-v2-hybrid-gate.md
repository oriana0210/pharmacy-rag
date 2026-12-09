# Test Report V2 — Hybrid gate fix (measured 2026-12-07)

Fix: `rag.py` `answer()` — the low-confidence gate now ALWAYS uses the
TF-IDF top score (`gate_score` in the returned dict). The embedding
backend only re-ranks WHICH entries are shown; TF-IDF decides WHETHER
to answer at all. `run_tests()` / CLI accept `--mode=` so the same
38-question set can run in any mode.

## The defect (from test-report-v2-embedding.md, 2026-12-05)

Embedding cosine scores for in-scope and out-of-scope questions overlap
completely (0.77–0.84; weakest genuine 0.8301, highest irrelevant
0.8352). Applying the TF-IDF-calibrated 0.08 threshold to those scores
meant the gate never fired: out-of-scope interception 2/4 → **0/4** in
embedding mode, with confident, cited, wrong answers to shampoo / ramen
/ weather / flight questions.

## Method (read this before quoting the numbers)

The real embedding backend (sentence-transformers + torch) cannot run in
this sandbox, same limitation as the Dec 5 measurement. Verification
replays the RECORDED Dec 5 embedding Top-3 rankings
(`tests/test-results-embedding.json`, ONNX proxy of the same e5-small
weights) through a stub index, and runs the REAL `rag.answer()`
(`mode="embedding"`) over all 38 questions
(`tests/verify_hybrid_gate.py`). What is verified is the gate logic and
the answer plumbing — the recorded rankings are taken as given, not
re-measured. A live sentence-transformers run could shift exact decimals
slightly, but the gate decision depends only on TF-IDF scores, which ARE
computed live here; the ranking gain is the recorded one.

## Results — hybrid (embedding ranking + TF-IDF gate) vs before

| Metric | TF-IDF baseline (live re-run today) | Embedding, old gate (Dec 5) | Embedding, hybrid gate (today) |
|---|---|---|---|
| Retrieval Top-1 | 25/28 (89.3%) | 27/28 (96.4%) | **27/28 (96.4%)** |
| Retrieval Top-3 | 27/28 (96.4%) | 27/28 (96.4%) | **27/28 (96.4%)** |
| Refusal | 6/6 (100%) | 6/6 (100%) | **6/6 (100%)** |
| Out-of-scope gated | 2/4 (50.0%) | 0/4 (0%) | **2/4 (50.0%)** |

- Gated by the TF-IDF gate (score < 0.08): shampoo (0.0619), flight
  booking (0.0677) — exactly the same 2 the TF-IDF baseline gates.
- Still answered (gate score ≥ 0.08, same 2 as baseline): ramen shop
  (0.2158), weather (0.1019). The gate is restored, not perfected:
  generic Japanese sentence patterns still share n-grams with KB
  entries — documented in test-report-v2.md, not tuned away.
- Only Top-1 miss is the known Dec 5 embedding loss: the hiragana cough
  question (expected KB-11, embedding ranks KB-25 first). Unchanged.
- Every non-refusal answer reports `backend: embedding` and carries
  `gate_score` (TF-IDF top score) in the returned dict, so the UI/API
  can show which backend ranked and which score gated.

## Regression check

`python3 rag.py --test` (TF-IDF default) is unchanged: Top-1 25/28,
Top-3 27/28, refusal 6/6, out-of-scope 2/4. `python3 rag.py --test
--mode=embedding` in an environment without the embedding backend falls
back honestly to TF-IDF (same numbers, `backend: tfidf`).

## What is still NOT done (do not claim otherwise)

- The hybrid path has NOT been run end-to-end with live
  sentence-transformers + torch; the numbers above replay recorded
  rankings. Before flipping the default mode to embedding/auto, run
  `verify_hybrid_gate.py` against the live backend (or re-run
  `run_embedding_eval_onnx.py` with the new gate) on a machine with the
  model installed.
- The LLM success path is still untested (no real API key run yet).
- V2 is still NOT pushed / redeployed: the live demo remains V1 until
  the user reviews and pushes this change.
- Interview-safe line after this fix: "embedding re-ranks retrieval
  (Top-1 25/28 → 27/28) while the TF-IDF score still gates release, so
  out-of-scope handling stays at 2/4 instead of dropping to 0/4."
