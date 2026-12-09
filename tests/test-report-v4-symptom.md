# Test Report V4 — Symptom search (new positioning build)

Run: 2026-12-07, Python 3.12. Build per `docs/product-document.md`:
symptom taxonomy (`data/symptoms.json`, 8 categories), symptom engine
(`symptom.py`), rebuilt UI (`app.py`), new API endpoint
(`POST /symptom-search`).

## Symptom suite — `python3 symptom.py --test`

Test set: `tests/symptom_cases.json` — 29 cases. Pass = expected
category at Top-1 (or, for TRIAGE cases, a blocking triage level with
zero matched categories; for NONE cases, zero matched categories).

| Language | Pass |
|---|---|
| English (en) | 11/11 (100%) |
| Japanese (jp) | 8/8 (100%) |
| Chinese (zh) | 10/10 (100%) |
| **Total** | **29/29 (100%)** |

Composition: 24 category cases across the 8 categories in 3 languages
(incl. one CAUTION carry-through case: pregnancy + cough in Chinese,
matched cough_phlegm with triage level CAUTION as required), 3
triage-blocked cases (JP chest/breathing, EN crushing chest pain, ZH
fever 3+ days), 2 out-of-scope cases (EN shampoo, JP weather chat).

**Caveat (honest):** the symptom phrases in `data/symptoms.json` and
the test inputs were written by the same author, and many test inputs
contain a taxonomy phrase verbatim (which earns the phrase boost by
design). 29/29 proves the pipeline — triage order, category matching,
card assembly — works end to end. It does NOT prove robustness to
unseen real-user phrasing; that needs a user-written test set, same
caveat as the V1 report.

## The one real failure found during this build (fixed, disclosed)

First run was 28/29. Failing case:

- **「胸が苦しくて息がしにくいです」 (JP, expected TRIAGE) returned
  triage level NONE.** The existing triage breathing-difficulty
  patterns covered 「息ができない／呼吸ができない」 but not the
  colloquial 「息がしにくい／息苦しい」. This exact sentence is the
  product document's Scenario 3, so the test input was NOT changed to
  hide the gap. Fix: `triage.py` breathing_difficulty JP patterns
  widened with `息がしにく|息苦し|呼吸が苦し` (narrow: these forms
  only ever express breathing distress). After the fix: symptom suite
  29/29, and the triage suite re-run is unchanged at 32/32 (no
  existing case contains these forms except one already-EMERGENCY
  case). No test case was edited; no symptom phrase was tuned against
  a failing case.

## Regression — existing suites, before vs after this build

| Suite | Before V4 | After V4 |
|---|---|---|
| `rag.py --test` (38 q) Top-1 | 25/28 (89.3%) | 25/28 (89.3%) |
| `rag.py --test` Top-3 | 27/28 (96.4%) | 27/28 (96.4%) |
| Refusal | 6/6 | 6/6 |
| Out-of-scope | 2/4 | 2/4 |
| `rag.py --test-triage` (32) | 32/32 | 32/32 |

No change. (`rag.py` and `retrieval.py` were not modified in this
build; `triage.py` received only the disclosed pattern widening above,
with identical suite results.)

## Interface verification (real runs, not code review)

- `py_compile`: rag.py, triage.py, retrieval.py, llm_answer.py,
  api.py, app.py, symptom.py, tools/import_products.py — all pass.
- Guarded imports: `python3 app.py` without streamlit prints install
  instructions (now pointing at the symptom CLI); `python3 api.py`
  without fastapi prints install instructions. No tracebacks.
- FastAPI (throwaway venv, FastAPI 0.165.2, TestClient): `GET /health`
  200 (36 entries); `POST /symptom-search` EN headache/fever → 200,
  triage NONE, matched [fever_pain], pharmacist card
  「すみません、頭痛と熱があります。解熱鎮痛剤の薬はありますか。」;
  JP emergency → 200, EMERGENCY, matched []; ZH cough → 200,
  [cough_phlegm]; `POST /ask` regression → KB-05/03/04 as before.
- Streamlit UI (throwaway venv, Streamlit 1.68.0, AppTest): initial
  render 0 exceptions; EN symptom search renders the category card
  including the large pharmacist card; JP emergency renders exactly
  one `st.error` containing 119 and NO drug-card content; ZH
  pregnancy+cough renders the CAUTION warning plus the cough card.
  0 exceptions in all flows. (Venvs were deleted after the runs.)
- CLI examples from the product document's acceptance criteria:
  EN headache/fever → fever_pain (score 0.371) with KB-08/09/29;
  ZH 有点咳嗽 → cough_phlegm (0.643) with KB-11/29; JP
  胸が苦しくて息がしにくい → EMERGENCY text only, no categories;
  EN "Do you sell shampoo?" → no categories, pharmacist fallback.

## What this build still does NOT have (unchanged truths)

- **No per-product PMDA label data.** All drug information shown comes
  from the 36 hand-written demo entries in knowledge.json
  (category-level general information). Per-product label dosage /
  contraindications / side effects are PMDA-stage fields (design in
  `docs/pmda-data-source-design.md`); the UI labels them as pending.
  Zero medical content was written for this build.
- **LLM live path still untested** (no API key in this environment);
  the gated layer remains default-off, exactly as in V2/V3.
- **Not pushed / not deployed.** The live Streamlit app still serves
  the pre-V4 UI. This build is local and verified locally only.
- Symptom matching is TF-IDF + phrase boost only; embedding-based
  symptom matching has not been evaluated.
