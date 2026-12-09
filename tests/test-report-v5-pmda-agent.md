# Test Report — V5: Real PMDA Data Ingestion + Tool-Calling Agent (2026-12-07)

## Task 1 — PMDA ingestion

Access: PMDA's official OTC search top page loads, but its search form is
JavaScript-driven and cannot be submitted through a text fetch. Product
data was instead read from PMDA's own official per-product pages, found
via web search restricted to PMDA domains:

- 3 products from the structured insert pages at `info.pmda.go.jp/ogo/…`
  (PMDA's official insert-information pages: 製品の特徴 / 使用上の注意 /
  効能・効果 / 用法・用量 / 成分分量 / 保管及び取扱い上の注意 /
  製造販売会社 / リスク区分等）.
- 1 product from the official insert PDF at
  `info.pmda.go.jp/downfiles/otc/PDF/…`.

### Products ingested (data/products.json — 4 records, all pmda_transcribed)

| ID | Product | Maker (per PMDA page) | Class | Categories | PMDA source |
|---|---|---|---|---|---|
| PRD-0001 | タイレノールＡ / Tylenol A | 東亜薬品株式会社 | 第2類 | fever_pain | https://www.info.pmda.go.jp/ogo/J0601013063_05_01 |
| PRD-0002 | ガスター１０ / Gaster 10 | 第一三共ヘルスケア株式会社 | 第1類 | stomach_pain | https://www.info.pmda.go.jp/ogo/K1103000023_07_01 |
| PRD-0003 | アレグラFX / Allegra FX | エスエス製薬株式会社 | 第2類 | allergy_hayfever | https://www.info.pmda.go.jp/ogo/J1201000287_09_02 |
| PRD-0004 | エスタック総合ＩＢ / Estac Sogo IB | エスエス製薬株式会社 | 第2類 | common_cold, cough_phlegm | https://www.info.pmda.go.jp/downfiles/otc/PDF/K2106000001_01_A.pdf |

Field population (per record):
- PRD-0001/0002/0003 (structured HTML pages): indications, label_dosage_text
  （用法・用量 + 用法関連注意）, contraindications （してはいけないこと）,
  cautions （相談すること item 1), side_effects （相談すること items 2–3),
  storage — all populated verbatim. `interactions` empty for all records:
  the inserts state combination prohibitions inside してはいけないこと,
  which is transcribed under contraindications (documented in each
  record's `notes`).
- PRD-0004 (scanned two-column PDF): indications, label_dosage_text,
  contraindications populated; cautions and side_effects are PARTIAL and
  storage has only item (1) — the parts of the source that the
  two-column scan made illegible were **omitted, not reconstructed**,
  and the omission is disclosed in the record's `notes`.
- `insert_updated_date` is empty for all 4: the PMDA pages/PDF text
  fetched do not display a revision date （改訂年月）, so no date was
  invented; the UI shows "not displayed on the PMDA source page".
- Excluded candidate: パブロンゴールドA〈錠〉 — its PMDA insert is a
  scanned-image PDF (pdftotext extracts ~nothing; the web renderer's
  OCR interleaves the two columns) and its risk class could not be
  read from any PMDA page actually fetched, so it was NOT ingested
  rather than filled from memory.

### Tier / import results (tools/import_products.py)

- Schema change: `review_status` enum extended with `pmda_transcribed`
  (between `draft` and `pharmacist_reviewed`); optional `category_ids`
  property added. Validation for the new tier requires
  source_status=pmda_insert, non-empty indications + label_dosage_text,
  and a product-specific PMDA URL (the generic search top page is
  rejected); an empty insert_updated_date is a warning, not an error,
  with a "verify, never guess" note.
- `data/products.json`: 4 valid, 0 held, 0 invalid → **4 convertible**
  (pharmacist_reviewed: 0, pmda_transcribed: 4), written to
  `data/knowledge-products.json` with the review-pending label baked
  into each entry's content.
- `data/products.sample.json` (bootstrap placeholders): unchanged
  behaviour — 5 valid, **5 held at the gate**, 0 convertible.
- Wiring: `products.py` is the structured index (only importable tiers
  are exposed; every returned record carries review_pending /
  review_label / pmda_source_url / insert_date_display). symptom.py
  adds `products` to each matched category; app.py renders a ◆ product
  card per product (label as st.warning, official fields, source as
  caption); `/symptom-search` returns them; `/health` reports
  `pmda_products: 4`. Verified live via uvicorn (fastapi 0.165.2,
  throwaway venv) and via Streamlit AppTest (streamlit 1.68.0).

## Task 2 — Tool-calling agent (agent.py)

Tools (OpenAI-compatible function schemas): `triage_check`,
`search_symptoms`, `get_pmda_products`, `get_kb_entry`.

- Enforcement: the orchestrator dispatches `triage_check` itself before
  any planning; EMERGENCY/URGENT terminates the run (trace = 1 step, no
  product content). The refusal gate also runs pre-planning (trace = 1
  step, refused=True).
- Planners: `llm` (OpenAI-compatible chat completions WITH
  tools/tool_choice, stdlib urllib, same conventions as llm_answer.py)
  — **code-complete, NOT live-tested (no API key in this environment)**;
  `router` — deterministic rule-based fallback, labelled as "not an
  LLM" in the module docstring, the CLI output, the API result
  (`planner`/`planner_note` fields) and the UI caption. An LLM failure
  falls back to the router and says so in `planner_note`.
- Wiring: CLI (`python3 agent.py "…"` prints planner line, numbered
  trace, answer), API `POST /agent-ask` → {answer, trace, triage,
  refused, planner, planner_note}, UI third tab "Agent (tool calling)"
  rendering the trace as numbered steps.

### Agent tests (tests/agent_cases.json — router mode, no key)

**12/12 passed.** Coverage: EN/ZH/JP symptom questions → trace
[triage_check, search_symptoms, get_pmda_products] with the expected
product in the answer (Tylenol A, Allegra FX, Gaster 10); product-name
questions (EN + JP) → get_pmda_products called; red-flag EN + JP →
trace contains ONLY triage_check, triage=EMERGENCY, no product content;
personal-dosage questions (JP + EN) → refused with only triage_check in
the trace; out-of-scope (shampoo, weather chat) → no get_pmda_products
call, no product content. First run was 10/12: the two out-of-scope
cases "failed" only because the checker treated the generic fallback
sentence ("No matching … PMDA product was found") as product content;
the check was tightened to the actual product-block markers
(indications label / source line) and the reason is recorded here —
the agent behaviour itself was correct in all 12 cases.

## Regression (all unchanged)

- `rag.py --test`: Top-1 25/28, Top-3 27/28, Refusal 6/6, Out-of-scope 2/4
- `rag.py --test-triage`: 32/32
- `symptom.py --test`: 29/29 (EN 11/11, JP 8/8, ZH 10/10)
- `agent.py --test`: 12/12 (router mode)
- py_compile: all modules OK; guarded imports (api.py / app.py without
  optional deps) still print instructions, no tracebacks.
- AppTest (streamlit 1.68.0, throwaway venv): initial render (3 tabs),
  symptom search → Tylenol ◆ card with review-pending warning, PMDA
  source + date caption, label dosage; JP emergency → single 119 error,
  zero drug content; Agent tab → trace steps + product answer +
  honest "router" planner caption. 0 exceptions throughout.

## Still NOT done (explicit)

- **Pharmacist review**: all 4 PMDA records are `pmda_transcribed`;
  no pharmacist has reviewed any transcription. The review-pending
  label stays on every surface until then.
- **More PMDA products/categories**: digestive, eye and skin categories
  have no PMDA product yet; PRD-0004 is a partial transcription
  (disclosed in its `notes`); insert revision dates are not displayed
  by the PMDA source pages and remain empty.
- **LLM modes untested**: neither the agent's `llm` planner nor
  llm_answer.py's generation success path has ever run against a real
  API key. All agent numbers above are router-mode numbers.
- **Not pushed / not deployed**: everything in this round is local;
  the live Streamlit site still runs the pre-V4 UI.
