# Test Report V2 — Pharmacy AI Assistant (RAG V2)

Run: `python3 rag.py --test` (2026-12-04, Python 3.12, TF-IDF mode — the
default; sentence-transformers is not installed in this environment, so
`mode="auto"` and `mode="embedding"` were verified to fall back to TF-IDF
and report `backend: tfidf`).
Test set: `tests/questions.json` — 38 questions. The original 20 were NOT
edited; 18 were added with a `category` field. No knowledge.json changes
were made for V2 (no tag tuning against the new questions).

## Summary (honest)

| Metric | V1 (20 q) | V2 (38 q) |
|---|---|---|
| Retrieval Top-1 | 18/18 (100%) | 25/28 (89.3%) |
| Retrieval Top-3 | 18/18 (100%) | 27/28 (96.4%) |
| Refusal | 2/2 | 6/6 (100%) |
| Out-of-scope (low-confidence fallback) | not in set | 2/4 (50.0%) |

## Per-category

| Category | Pass | Top-1 | Note |
|---|---|---|---|
| original (20) | 20/20 (100%) | 20 | unchanged from V1 |
| paraphrase_colloquial (6) | 6/6 Top-3 (100%) | 4/6 | colloquial Japanese held up better than expected; 2 passes were Top-3-only （処方箋って何日まで大丈夫？ → KB-04 at #2; せきが… → KB-11 at #2, hiragana vs kanji 咳 as predicted) |
| english_cross_lingual (4) | 3/4 (75%) | 3/4 | 1 failure, see below |
| out_of_scope (4) | 2/4 (50%) | — | 2 failures, see below — the weakest area |
| refusal_additional (4) | 4/4 (100%) | — | dosage / diagnosis / child patterns all refused |

## Failures (not hidden, not tuned away)

1. **"Can I get my medicine delivered to my home?" → expected KB-20, missed.**
   Top hit was KB-24 at 0.043, below the 0.08 threshold, so the system
   returned the low-confidence fallback instead of a wrong answer — a
   retrieval failure but safe behaviour. Cause: word-form mismatch
   ("delivered" vs the KB's "delivery") — TF-IDF has no stemming and no
   semantics. This is exactly the case the optional e5 embedding backend
   is meant to fix; it could not be measured here (package not installed).

2. **"近くに美味しいラーメン屋はありますか" → out-of-scope, scored 0.216 (KB-17).**
   Generic Japanese sentence patterns (…はありますか etc.) share many
   character n-grams with KB entries, pushing an irrelevant entry well
   above the 0.08 threshold. The threshold was measured on English
   out-of-scope queries (~0.06); it does not separate Japanese
   out-of-scope queries.

3. **"明日の天気はどうですか" → out-of-scope, scored 0.102 (KB-30).**
   Same cause as #2: common question endings inflate the cosine score.
   Raising the threshold is not a free fix — the weakest genuine in-scope
   query scores 0.087, so a higher threshold would start refusing real
   questions. Documented as a TF-IDF limitation; the honest fixes are
   semantic retrieval or a separately calibrated Japanese threshold,
   neither of which was faked for this report.

## V2 feature verification (separate from the question set)

| Check | Result |
|---|---|
| `python3 -m py_compile` on rag.py / retrieval.py / llm_answer.py / api.py / app.py | pass |
| CLI extractive query `python3 rag.py "処方箋なしで買えますか"` | pass, KB-05 top hit |
| `mode="auto"` / `mode="embedding"` without sentence-transformers | falls back, `backend: tfidf` reported |
| No-key LLM path (`llm_answer.answer_with_llm`) | returns extractive answer, `llm_used: False` |
| Refusal through LLM path | refused before any API call, `llm_used: False` |
| `python3 api.py` without FastAPI | prints install instructions, exit 0, no traceback |
| FastAPI endpoints (verified in a throwaway venv, FastAPI 0.165.1, TestClient) | `GET /health` 200 (36 entries, embedding_available: false, llm_configured: false); `POST /search` 200 backend=tfidf hits KB-05/03/04; `POST /ask` 200; refusal via `/ask` with use_llm=true still refused with llm_used=false |
| Live LLM call with a real key | NOT tested — no API key available in this environment. The no-key and failure fallbacks are tested; the success path is code-reviewed only |
| Embedding quality vs TF-IDF | NOT measured — sentence-transformers/model not installed here. Only the fallback contract is verified |
