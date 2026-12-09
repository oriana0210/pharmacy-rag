# Test Report V3 — Symptom Red-Flag Triage (2026-12-07)

New positioning (user, 2026-12-07): multilingual fuzzy symptom search for
foreign users in Japan, reference information only. The triage layer
(`triage.py`, pure stdlib, deterministic rules, no LLM) is the first
safety layer for symptom input. It runs **first** in `rag.answer()` —
before the refusal gate and before any retrieval.

Run: `python3 rag.py --test-triage` (Python 3.12). Cases:
`tests/triage_cases.json` — 32 cases (EMERGENCY 11, URGENT 5, CAUTION 6,
NONE/pass-through 10; JP/EN/ZH covered at every level).

## Results

| Level | Pass |
|---|---|
| EMERGENCY | 11/11 |
| URGENT | 5/5 |
| CAUTION | 6/6 |
| NONE (pass-through) | 10/10 |
| **Total** | **32/32 (100%)** |

Honesty note: 32/32 on an author-written case set proves the rules fire
as designed; it does not prove coverage of real-world phrasing. The set
is deliberately weighted toward false-positive discipline (10 mild
JP/EN/ZH queries — mild headache, slight fever, mild cough, store
questions — must all pass through untouched), because a triage layer
that blocks ordinary queries would make the tool unusable.

## Pattern changes made after the first run (documented, not silent)

First run was 30/32. Two failures, both pattern-coverage bugs, fixed and
re-run to 32/32:

1. EN stroke case "My face is drooping on one side and my speech is
   slurred" → got NONE. The patterns expected "face drooping" /
   "slurred speech" word order; real phrasing reverses both. Patterns
   widened to `face.{0,10}droop` and `speech.{0,10}slurred|slurred speech`.
2. JP worsening-despite-OTC case 「市販薬を飲んでも症状が良くなりません」
   → got NONE. The pattern used 良くならない (plain negative) but the
   polite form is 良くなりません (なり stem, not なら). Added
   良くなりません to the alternation.

No case text was edited to make a failure pass; only the rule patterns
changed, as recorded above.

## Integration verification

- `llm_answer.answer_with_llm` on an EMERGENCY query returns
  `llm_used=False`, 0 hits — triage stops before any API call.
- CAUTION query (pregnancy, JP) proceeds to retrieval (3 hits) and the
  answer dict carries `triage.level = CAUTION` with the warning text;
  `app.py` renders it with `st.warning` before results, EMERGENCY/URGENT
  with `st.error` and no results.
- `api.py` verified live in a throwaway venv (FastAPI 0.165.2,
  TestClient; venv deleted after): `/ask` on an emergency query returned
  200 with `triage.level = EMERGENCY` and 0 hits; a caution (pregnancy)
  query returned `CAUTION` with 3 hits; a normal query returned `NONE`
  with KB-05 on top; `/health` 200.
- CLI checks: EN emergency and JP emergency print the trilingual
  119/ER message with no drug information; CN mild cough
  (「有点咳嗽，想看看止咳药」) passes through to normal retrieval (KB-11 top hit);
  normal JP query (処方箋なしで買えますか) unchanged (KB-05 top hit).

## Regression check — existing 38-question suite

`python3 rag.py --test` after integration, compared with the pre-triage
baseline run the same day:

| Metric | Before triage | After triage |
|---|---|---|
| Retrieval Top-1 | 25/28 (89.3%) | 25/28 (89.3%) |
| Retrieval Top-3 | 27/28 (96.4%) | 27/28 (96.4%) |
| Refusal | 6/6 | 6/6 |
| Out-of-scope | 2/4 | 2/4 |
| Original 20 | 20/20 | 20/20 |

No change. Expected interactions, verified in the output: the pregnancy
question (KB-26) now travels the CAUTION path (warning prepended,
retrieval unchanged); the child-dosage refusal questions are CAUTION
at triage and still refused by the refusal gate afterwards — triage
does not replace the refusal gate, it precedes it.

## Known limitations (not hidden)

- Rule-based triage only catches phrasings its patterns anticipate.
  Misspellings, other languages (only JP/EN/ZH at launch), and indirect
  descriptions ("my chest feels heavy since yesterday") can slip to
  NONE. This is a first safety layer, not a medical triage service, and
  the UI must keep saying so.
- CAUTION's child-under-6 rule matches any mention of a child, including
  benign information questions. That is intentional (warning shown,
  information still available) but it will over-warn; acceptable for
  CAUTION, would not be acceptable for a blocking level.
- Fever-duration detection covers explicit "3日 / 3 days / 3天" style
  phrasing; vague durations ("for a while", 「しばらく」) are not caught.
