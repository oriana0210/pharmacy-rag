# Test Report V2 — Embedding backend (measured 2026-12-05)

Run: 2026-12-05, Python 3.12, ONNX Runtime 1.32. Same 38-question set as
`test-report-v2.md` (`tests/questions.json`, original 20 unchanged).
TF-IDF baseline re-run the same morning for a like-for-like comparison:
Top-1 25/28 (89.3%), Top-3 27/28 (96.4%), refusal 6/6, out-of-scope 2/4.

## Method (read this before quoting the numbers)

The project's `retrieval.py` embedding backend needs sentence-transformers
+ torch. That exact path could NOT be run in this sandbox: the PyTorch
CDN returned 403, and the PyPI torch wheel is too large for the 512 MB
`/tmp` staging area. So this measurement uses ONNX Runtime with Xenova's
**int8-quantized ONNX export of the same weights**
(`intfloat/multilingual-e5-small`), mean pooling, and the identical
`"passage: "` / `"query: "` prefixes and passage text construction as
`retrieval.EmbeddingIndex`. It is a faithful proxy of the e5 backend, not
a run of `retrieval.py` itself: ranking patterns (Top-1/Top-3, which
question is fixed or lost) are the robust signal; exact decimals may shift
slightly under sentence-transformers + torch. Reproduce with
`tests/run_embedding_eval_onnx.py` (needs `onnxruntime`, `transformers`,
and the Xenova model files in `~/.cache/e5-onnx/`).

## Summary — embedding vs TF-IDF (same 38 questions)

| Metric | TF-IDF (baseline) | Embedding (e5-small) |
|---|---|---|
| Retrieval Top-1 | 25/28 (89.3%) | **27/28 (96.4%)** |
| Retrieval Top-3 | 27/28 (96.4%) | 27/28 (96.4%) |
| Refusal | 6/6 (100%) | 6/6 (100%) |
| Out-of-scope (0.08 gate) | 2/4 (50.0%) | **0/4 (0%)** |

## Per-category

| Category | TF-IDF Top-1 / Top-3 | Embedding Top-1 / Top-3 |
|---|---|---|
| original (20) | 20 / 20 | 20 / 20 |
| paraphrase_colloquial (6) | 4 / 6 | 5 / **5** |
| english_cross_lingual (4) | 3 / 4 | **4 / 4** |
| out_of_scope (4) | — (2/4 gated) | — (0/4 gated) |
| refusal_additional (4) | 4 / 4 | 4 / 4 |

## What embedding fixes

1. **English delivery question now hits.** "Can I get my medicine
   delivered to my home?" → KB-20 at Top-1 (0.8301), the exact case
   TF-IDF missed on the delivered/delivery word-form mismatch. But it is
   the weakest in-scope score in the whole set, and the Top-3 are within
   0.005 of each other (KB-20 0.8301, KB-33 0.8275, KB-24 0.8252) — a
   near-tie, not a comfortable win.
2. **Colloquial Japanese Top-1 improves 4/6 → 5/6** (e.g. 頭痛薬のおすすめ
   now lands Top-1).

## What embedding loses

3. **Hiragana cough question drops out of Top-3.** 「せきが止まらないときに
   使う薬はありますか」 (expected KB-11): TF-IDF put KB-11 at #2 via
   character n-grams; embedding ranks three other cough-related entries
   KB-25/KB-27/KB-24 at 0.8547–0.8585 and KB-11 is not in the Top-3 at all.
   Semantic near-miss: the model knows it is about cough medicine, but
   cannot tell which cough entry is the right one.
4. **The 0.08 low-confidence gate stops working.** Embedding cosine scores
   for the four out-of-scope questions are 0.7706–0.8352 (shampoo 0.7932,
   ramen 0.8352, weather 0.8149, flight booking 0.7706) — far above 0.08,
   so the gate never fires and all four would get confident, wrong answers
   with citations. On this set no absolute threshold can separate them:
   weakest genuine question scores 0.8301, highest irrelevant scores
   0.8352 — they overlap. Top-1 minus Top-2 margin does not separate them
   either (in-scope margins go down to 0.0026; out-of-scope 0.0026–0.0438).

## Implication for the push decision

- **Pushing V2 now is still safe**: the default mode is TF-IDF
  (`app.py` defaults to TF-IDF, `answer()` defaults to `mode="tfidf"`),
  so the shipped behaviour is exactly the verified TF-IDF behaviour.
  Embedding stays opt-in.
- **Do NOT flip the default to embedding/auto yet.** The ranking gain
  (Top-1 +2) is real, but the safety gate is calibrated for TF-IDF scores
  and is meaningless on cosine scores. Before any default flip, the gate
  needs its own work — e.g. a separately calibrated embedding threshold
  (note 0.85 would also kill the weakest genuine question), or keeping
  the TF-IDF score as the gate while using embedding only to re-rank.
- **Resume line that is now safe to write**: "dual retrieval
  (TF-IDF + multilingual-e5-small); embedding raises Top-1 from 25/28 to
  27/28 and fixes cross-lingual retrieval (English 4/4)". Do NOT write
  "embedding improves accuracy overall" — Top-3 is unchanged and
  out-of-scope handling regresses under the current gate.
