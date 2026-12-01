# Pharmacy AI Assistant — RAG MVP（薬局AIアシスタント）

A minimal, working Retrieval-Augmented Generation (RAG) proof-of-concept for a
retail pharmacy: store-service FAQ + general OTC drug information, answered
**extractively** from a curated knowledge base with source citations, in
Japanese + English. Built as a personal portfolio project (independent work).

> Safety first: this system gives **general information only**. It never
> diagnoses, never recommends a dosage, and directs personal medical
> questions to a pharmacist or doctor.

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
radius) are fictional sample data for the fictional store in this PoC.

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

## Test results (summary)

20-question set: Top-1 18/18, Top-3 18/18, refusal 2/2 — **with the caveat**
that the questions are author-written; out-of-set probes exposed two real
failures (out-of-scope queries, missed-dose phrasing), both fixed and
documented in `tests/test-report.md`.
