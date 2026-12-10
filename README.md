# Pharmacy Guide Japan — Symptom Search for Foreign Users in Japan（薬局ガイド）

**Built product (V5, 2026-12-07; full PMDA dataset wiring 2026-12-09;
spec: `docs/product-document.md`).**
A fuzzy symptom-search tool for **foreign users in Japan**: type your
symptoms in your own language (English / Chinese / Japanese) and get
the categories of medicine registered in Japan for that kind of
symptom, where each category is obtained (pharmacy / pharmacist
consultation / hospital), the category-level general information with
citations, and a large Japanese communication card to show a
pharmacist. **Reference only — not medical guidance**: no diagnosis, no
personal recommendation. Symptom red flags are triaged before any
retrieval (EMERGENCY/URGENT show no drug information at all).

**Real PMDA data is now included (V5), and the full crawled dataset
is wired in (2026-12-09).** Category-level information still comes
from the 36 hand-written demo entries in `knowledge.json` (honestly
labelled). Per-product data comes from two sources, both transcribed
verbatim from official PMDA package-insert pages: `data/products.json`
holds **4 hand-curated products** — Tylenol A (fever/pain), Gaster 10
(stomach), Allegra FX (allergy/hay fever), Estac Sogo IB (cold/cough)
— and `data/products_full.jsonl` holds the crawler output
(`tools/crawl_pmda.py`). `products.py` serves both together,
deduplicated by PMDA product identity with the curated records taking
precedence: **9,352 products served** (4,387 of them mapped to a symptom category; the rest are
searchable by product name via the agent tool and the API). The full crawl finished 2026-12-10:
`data/products_full.jsonl` holds 9,351 crawled records out of the enumerated OTC universe of
9,919 products (enumeration evidence: `docs/pmda-crawl-recon.md`); 499 products failed to parse
and 69 were PDF-only inserts that were skipped, so 568 catalog entries produced no record. Every
served record carries its PMDA source URL, its insert revision date
where the source shows one, and the mandatory label **"transcribed
from the official PMDA package insert — pharmacist review pending"**
(tier `pmda_transcribed`; pharmacist review has NOT happened yet).
The 4 hand-curated records' source pages do not display an insert
revision date, so that field is honestly shown as "not displayed on
the source page" rather than guessed. Curation pipeline:
`docs/pmda-data-source-design.md`, schema `data/product_schema.json`,
importer `tools/import_products.py` (draft records are still held at
the gate; the 4 curated records convert to
`data/knowledge-products.json`).

**Tool calling (V5).** `agent.py` exposes the system as
OpenAI-compatible function-calling tools — `triage_check`,
`search_symptoms`, `get_pmda_products`, `get_kb_entry` — with the
orchestrator enforcing triage FIRST (a blocking result ends the run;
no other tool is called) and the refusal gate before planning. With an
LLM API key the planner is the model (code-complete, **not live-tested
yet**); without one, a deterministic fallback router runs the same
tool loop offline and is labelled as such everywhere. Every run
returns the ordered tool trace — visible in the CLI, the API
(`POST /agent-ask`) and the Streamlit "Agent (tool calling)" tab.

**Trilingual UI + machine translation with disclaimer (2026-12-10).**
A language selector at the top of the Streamlit app （日本語 / English /
中文， default English) switches every UI string — hero, warning
banner, tabs, guide text, input/button labels, product-card field
labels, safety rules, captions — via the human-written dictionary in
`i18n_ui.py`. Search results follow the selected language: Japanese
mode shows the official PMDA insert text only （公式原文）; English /
Chinese modes show a **machine translation first** (new module
`translate.py`: pure-stdlib, provider chain Microsoft Edge translator
→ MyMemory → Google gtx, in-memory cache, ~450-character
sentence-boundary chunking, only the displayed products' non-empty
fields are translated — never the whole 9,351-record dataset), with
the Japanese original attached below each card and the exact notice
on every translated card — ZH: “本段为机器翻译，仅供参考。药品信息以
PMDA 日文原文为准。” / EN: "Machine translation — for reference only.
The Japanese PMDA original is authoritative." If every provider
fails, `translate_text` returns None (it never raises and never
invents a translation) and the UI shows the Japanese original with a
trilingual "translation unavailable" notice. The pharmacist
communication card stays in Japanese in every mode (it is shown to a
Japanese pharmacist), with a one-line gloss in the selected language.
Triage messages were already trilingual and are unchanged. Unit tests
with mocked providers: `tests/test_translate.py` (15 tests — fallback
order, cache, chunking, failure-returns-None).

## Run the built product

```bash
# Symptom search CLI (no dependencies, Python 3.9+)
python3 symptom.py "I have a headache and a fever"
python3 symptom.py "有点咳嗽"
python3 symptom.py "胸が苦しくて息がしにくいです"   # -> triage only, no categories
python3 symptom.py --test                            # 29 symptom cases, per-language

# Agent CLI — prints the tool trace + answer (router mode without a key)
python3 agent.py "I have a headache and fever, what can I get at a pharmacy?"
python3 agent.py --test                              # 12 agent cases (router mode)

# PMDA product import / validation
python3 tools/import_products.py data/products.json --kb-out data/knowledge-products.json
python3 products.py                                  # summarise the served PMDA products (curated + crawled)

# Web UI (symptom search / Q&A / Agent tabs)
pip install streamlit
streamlit run app.py

# API (optional deps): POST /symptom-search, /agent-ask, /ask, /search; GET /health
pip install -r requirements-optional.txt
uvicorn api:app --reload

# Original Q&A engine (unchanged)
python3 rag.py "処方箋なしで買えますか"
python3 rag.py --test            # 38-question suite
python3 rag.py --test-triage     # 32-case triage suite
```

Test reports: V5 PMDA + agent build — `tests/test-report-v5-pmda-agent.md`
(agent 12/12 in router mode; all legacy suites unchanged). V4 symptom
build — `tests/test-report-v4-symptom.md`. Earlier reports in `tests/`
document V1–V3 honestly, including known failures.

---

## History — how this was built (V1–V3)

A minimal, working Retrieval-Augmented Generation (RAG) proof-of-concept for a
retail pharmacy: store-service FAQ + general OTC drug information, answered
**extractively** from a curated knowledge base with source citations, in
Japanese + English. Built as a personal portfolio project (independent work).

> Safety first: this system gives **general information only**. It never
> diagnoses, never recommends a dosage, and directs personal medical
> questions to a pharmacist or doctor.

## Positioning (V3, set 2026-12-07)

**A multilingual fuzzy symptom-search tool for foreign users in Japan.**
You type symptoms in your own language (Japanese / English / Chinese);
the system retrieves **officially registered drug information as
reference only** — what kind of medicine is registered for such
symptoms, whether it is obtained at a pharmacy (and whether a
pharmacist's guidance is required) or only through a hospital, and the
drug's official label information (indications, label dosage,
contraindications, side effects), cited per record to its official
source. **This is not medical guidance**: no diagnosis, no personal
recommendation. Symptom red flags are triaged before any retrieval
(see below), and the production data source is designed around PMDA
official package inserts — see `docs/pmda-data-source-design.md`.
(Historical note: at V3 the knowledge base was still only the 36
hand-written demo entries from V1 and PMDA records were designed and
gated, not yet ingested. Superseded by V5 and the 2026-12-09 full
dataset wiring — see the top of this file.)

## Safety pipeline order (V3)

```
  Question (symptom or other)
        |
        v
  [0] triage.py — symptom red-flag triage (JP/EN/ZH, deterministic)
        |-- EMERGENCY --> 119 / ER message, NO drug information
        |-- URGENT -----> "see a doctor today", NO drug information
        |-- CAUTION ----> warning shown prominently, retrieval continues
        |-- NONE -------> continue
        v
  [1] Refusal gate (personal diagnosis / personal dosage)
        v
  [2] Retrieval (TF-IDF gate + optional embedding re-ranking)
        v
  [3] Low-confidence fallback -> extractive answer with citations
        v
  [4] Optional gated LLM rewrite (llm_answer.py) — never reached
      when [0]-[3] stopped the request
```

## Architecture

```
                ┌────────────────────┐
  knowledge.json│ 36 entries (id,    │
  (curated KB)  │ title, category,   │
                │ content, tags)     │
                └─────────┬──────────┘
                          │ build at startup
                          ▼
                ┌────────────────────┐     ┌──────────────────────┐
  Question ───► │ Refusal gate       │────►│ Safe-completion reply │
  (JP / EN)     │ (diagnosis/dosage  │ yes │ (consult pharmacist/  │
                │  regex rules)      │     │  doctor)              │
                └─────────┬──────────┘     └──────────────────────┘
                          │ no
                          ▼
                ┌────────────────────┐
                │ TF-IDF retrieval   │  tokens = latin words + CJK
                │ (pure Python)      │  uni/bi/trigrams; title & tags
                │ top-3, cosine      │  weighted x2
                └─────────┬──────────┘
                          ▼
                ┌────────────────────┐
                │ Low-confidence     │  top score < 0.08 → "not found,
                │ fallback           │  please ask a pharmacist"
                └─────────┬──────────┘
                          ▼
                Answer = top entries verbatim + citations
                (entry id + title) + safety note for drug/safety topics

  UIs: rag.py (CLI)  |  app.py (Streamlit)
```

No third-party packages and no API keys are needed for the default mode:
retrieval and answering are extractive, so the "generation" step is a
faithful quotation of curated entries — it cannot hallucinate drug facts.

## Files

| File | Role |
|---|---|
| `knowledge.json` | 36 curated entries: store services （営業時間・保険・配送・ポイント等）, prescription process, OTC categories （解熱鎮痛・感冒・胃薬・アレルギー等）, safety topics （飲み合わせ・妊娠中・子供・高齢者等） |
| `rag.py` | TF-IDF index, refusal gate, answer function, CLI, `--test` mode |
| `app.py` | Minimal Streamlit UI (guarded import; CLI works without it) |
| `tests/questions.json` | 20 test questions with expected entry ids / REFUSAL |
| `tests/test-report.md` | Measured results, weak cases, fixes — read this for honest numbers |

## Data sources

All entries are **hand-written for this PoC** in the style of public pharmacy
FAQ pages and general OTC package information （効能・注意書きの一般的な記述）.
No real patient data, no scraped medical databases. Drug entries state
general category information only and every drug/safety entry carries a
"consult a pharmacist/doctor" note. Store facts (hours, point card, delivery
radius) are sample data created for demonstration purposes.

## Safety rules

1. **Refusal gate first.** Questions requesting a personal diagnosis or a
   dosage ("診断して", "何錠飲めば", "子供に飲ませていい", "how many tablets
   should I…", first-person symptom + "what should I take") return a fixed
   safe-completion message directing the user to a pharmacist/doctor.
2. **Extractive answers only.** The system quotes curated entries; it does
   not generate free-text medical claims.
3. **Citations always.** Every answer lists entry ids + titles.
4. **Low-confidence fallback.** If the best match scores < 0.08 (measured
   noise level), it says so instead of presenting an irrelevant entry.
5. **Safety suffix.** Drug/safety-category answers surface the
   "general information — consult a professional" note.

## How to run

```bash
# CLI (no dependencies, Python 3.9+)
python3 rag.py "質問：処方箋なしで買えますか"
python3 rag.py "What time do you close?"
python3 rag.py --test            # run the 20-question test set
python3 rag.py --test --json     # machine-readable results

# Streamlit UI
pip install streamlit
streamlit run app.py
```

## Deploy on Streamlit Community Cloud

1. Push this folder to a GitHub repository.
2. On share.streamlit.io: New app → select the repo → main file `app.py`.
3. No secrets are required for the default (extractive) mode.
4. `rag.py` and `knowledge.json` must sit next to `app.py` (they do).

## Extension path (how this becomes a "real" RAG)

1. **Embeddings + vector DB:** replace the TF-IDF index in `rag.py` with
   sentence embeddings (e.g. a multilingual model) stored in **Chroma** or
   **FAISS**; keep the same `answer()` contract (hits → citations). This is
   the proper fix for the colloquial/cross-lingual weakness documented in
   the test report.
2. **LLM generation:** if `OPENAI_API_KEY` (or another provider key) is set
   in the environment, add a generation step that receives *only* the
   retrieved entries as context, is instructed to answer solely from them,
   to keep the citations, and to refuse anything the context doesn't cover.
   The refusal gate and low-confidence fallback stay in front of the LLM —
   they do not get delegated to the prompt.
3. **Larger KB:** import real store FAQ + OTC package-insert text
   (with pharmacist review of every entry before it goes live).
4. **Evaluation:** grow `tests/questions.json` with real, pharmacist-written
   questions (not author-written ones) and track Top-1/Top-3 + refusal
   precision/recall per release.

## V2 upgrades (2026-12-04) — what changed and why

V1 proved the safety pipeline. V2 adds exactly the four capabilities that
junior AI-application job postings actually ask for — semantic retrieval,
an LLM generation layer, an API layer, and category-based evaluation —
each kept optional so the deployed demo stays light and the V1 behaviour
is unchanged by default.

| # | Upgrade | File(s) | Job-market rationale |
|---|---|---|---|
| 1 | Dual retrieval: TF-IDF baseline + optional `intfloat/multilingual-e5-small` embeddings via sentence-transformers, `answer(mode="tfidf"\|"embedding"\|"auto")` | `retrieval.py`, `rag.py` | Postings ask for embeddings / vector search experience; showing a measured baseline *and* a semantic backend — with graceful fallback when the heavy model is absent — demonstrates the comparison, not just the buzzword. Streamlit Cloud never installs the model. **2026-12-07 fix:** the low-confidence gate now always uses the TF-IDF top score (`gate_score` in the answer dict); embedding only re-ranks which entries are shown. This restores out-of-scope interception to 2/4 in embedding mode (it had fallen to 0/4 when the 0.08 TF-IDF threshold was applied to cosine scores) while keeping embedding Top-1 at 27/28 — see `tests/test-report-v2-hybrid-gate.md`. |
| 2 | Gated LLM generation: only with `OPENAI_API_KEY` / `LLM_API_KEY` set, calls an OpenAI-compatible chat API with stdlib `urllib` (no new dependency), context = retrieved Top-3 only, must cite `[KB-xx]`, must refuse if context is insufficient | `llm_answer.py` | Postings ask for LLM API integration; the interview-grade point is the *gating*: the refusal gate and the 0.08 low-confidence threshold run in code **before** any LLM call and are never delegated to the prompt. No key or any API failure → extractive answer unchanged. The key is never logged. |
| 3 | FastAPI layer: `GET /health`, `POST /search` (retrieval only), `POST /ask` (full pipeline, optional `use_llm`) | `api.py`, `requirements-optional.txt` | Postings ask for REST API delivery of AI features. FastAPI/uvicorn live in `requirements-optional.txt`, not `requirements.txt`, so the Streamlit deployment stays light; without FastAPI, `python3 api.py` prints install instructions instead of crashing. |
| 4 | Evaluation expansion: 20 → 38 questions with categories (paraphrase/colloquial Japanese, English cross-lingual, out-of-scope, extra refusal), per-category reporting in `rag.py --test` | `tests/questions.json`, `tests/test-report-v2.md` | Postings ask for evaluation practice. Results are reported honestly, including the failures: Top-1 25/28, Top-3 27/28, refusal 6/6, out-of-scope 2/4. Japanese out-of-scope queries defeat the 0.08 threshold (generic sentence patterns share n-grams) — documented, not tuned away. |

Run the V2 pieces:

```bash
python3 rag.py --test                       # 38-question set, per-category results
python3 rag.py "質問" --mode=auto           # embedding if available locally, else TF-IDF (backend printed to stderr)

pip install -r requirements-optional.txt    # FastAPI layer (optional)
uvicorn api:app --reload                    # GET /health, POST /search, POST /ask

OPENAI_API_KEY=... python3 -c "from llm_answer import answer_with_llm; print(answer_with_llm('営業時間は？')['text'])"
# optional env: LLM_API_KEY (alt key name), LLM_BASE_URL / OPENAI_BASE_URL, LLM_MODEL (default gpt-4o-mini)
```

## Test results (summary)

20-question set: Top-1 18/18, Top-3 18/18, refusal 2/2 — **with the caveat**
that the questions are author-written; out-of-set probes exposed two real
failures (out-of-scope queries, missed-dose phrasing), both fixed and
documented in `tests/test-report.md`.

## V3 changes (2026-12-07) — new positioning retrofit

| # | Change | File(s) |
|---|---|---|
| 1 | Symptom red-flag triage layer: deterministic JP/EN/ZH rules, 3 levels (EMERGENCY / URGENT / CAUTION), runs FIRST in `answer()`; EMERGENCY/URGENT return no drug hits; CAUTION carries a prominent warning through the result, the API and the UI | `triage.py`, `rag.py`, `llm_answer.py`, `api.py`, `app.py`, `tests/triage_cases.json` (32 cases: EMERGENCY 11/11, URGENT 5/5, CAUTION 6/6, pass-through 10/10 — see `tests/test-report-v3-triage.md`) |
| 2 | PMDA data-source design: source survey (PMDA's two search systems + MHLW lists, with URLs), OTC-only scope, insert-section → schema field mapping, curation pipeline with a pharmacist-review gate, honest legal notes | `docs/pmda-data-source-design.md` |
| 3 | Product schema + category-level sample records (medical fields intentionally empty placeholders — no fabricated label data) | `data/product_schema.json`, `data/products.sample.json` |
| 4 | Product importer: validates records against the schema rules and converts ONLY `pharmacist_reviewed` records into knowledge.json format; drafts are held at the gate | `tools/import_products.py` (sample run: 5 valid, 5 held, 0 emitted — the intended bootstrap state) |

Run the new pieces:

```bash
python3 rag.py --test-triage                 # 32 triage cases, per-level results
python3 rag.py --test                        # existing 38-question suite (unchanged numbers)
python3 tools/import_products.py data/products.sample.json
```
