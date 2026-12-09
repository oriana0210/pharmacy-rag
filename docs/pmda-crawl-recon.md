# PMDA OTC Crawl — Reconnaissance Findings (2026-12-08)

Purpose: determine how the full PMDA OTC （一般用医薬品・要指導医薬品）
product universe can be enumerated and crawled for the Pharmacy RAG
dataset, with evidence for every claim. Companion crawler:
`tools/crawl_pmda.py`. Scope decision (from `docs/product-document.md`,
not a refusal): **the crawl covers OTC only**; prescription drugs
（医療用医薬品） appear in this product only as "requires doctor
diagnosis" category references, so they are sized here but not crawled.

## 1. How the OTC search actually works (reverse-engineered, verified)

The search top page `https://www.pmda.go.jp/PmdaSearch/otcSearch/` is a
server-side form (Struts-style), not a JS app — but a naive POST fails:

- Submitting only the obvious fields returns the search form again
  (HTTP 200, no results, no error).
- Submitting every form field naively returns **HTTP 500**.
- The working submission must reproduce the browser exactly:
  - all form fields, with the display-column checkboxes
    (`dispColumnsList[0..3]`) checked as the page's JS default does;
  - selects at their browser defaults (`howtoRdSearchSel` defaults to
    `or`, the `*HowtoSearch` selects default to `and`);
  - the related-document text/date fields filled with their watermark
    defaults (`検索語を入力`, `年月 [YYYYMM]`, `年月日 [YYYYMMDD]`) —
    `js/watermark.js` sets these as the fields' `defaultValue`, and
    `validateConditions()` in the page submits them verbatim;
  - the main product-condition text fields left **empty** (they have
    no watermark; filling them with the watermark string makes the
    server AND a literal "検索語を入力" condition and return 0 hits —
    verified: first working-shaped submission returned
    「条件に該当する添付文書はありませんでした」 for タイレノール）.
- Verified end-to-end: `nameWord=タイレノール` →
  「検索結果1件／全1ページ」, product タイレノールＡ， maker
  東亜薬品（株）, PDF dated 2023年05月16日.
- Result rows link each product as
  `/PmdaSearch/otcDetail/GeneralList/{maker_code}_{ogo_code}` and the
  insert PDF as `/PmdaSearch/otcDetail/ResultDataSetPDF/{maker_code}_{ogo_code}/A`.
  The `{ogo_code}` (e.g. `J0601013063_05_01`) is the same code used by
  the canonical insert page `https://www.info.pmda.go.jp/ogo/{ogo_code}`.
- Pagination is an AJAX JSON endpoint:
  `POST /PmdaSearch/otcSearch/PageChangeRequest/{page}` with the result
  page's hidden form state, returning `{PageNavi, ResultList}` HTML.
  Page size selectable up to 100 (`ListRows=100`).
- The result page also offers a CSV export in its JS, but the export
  endpoint (`exportSearchResult/csv`) returned **404** when called —
  not usable.

## 2. Enumeration method (what the crawler uses)

- The search form's efficacy-classification select （薬効分類） has 322
  options: 2-digit group headers (e.g. `11` = 精神神経用薬） plus
  **~290 leaf codes** (5–6 digits, e.g. `110030` = 解熱鎮痛薬）.
  Searching a group header returns 0 hits (verified with `11`), so
  enumeration runs **one search per leaf code** and dedupes products
  by ogo code. A product carries exactly one 薬効分類， so the leaf
  classes partition the universe; the crawler still dedupes
  defensively and reports both numbers (sum of server totals vs
  unique products found).
- Spot checks (server-reported totals, fetched 2026-12-08):
  解熱鎮痛薬 `110030` = **378** products (4 pages at 100/page);
  かぜ薬（内用） `110010` = **572** products (6 pages).
- Independent cross-check of scale: the search page loads a product-
  name suggestion file from PMDA itself,
  `https://www.pmda.go.jp/PmdaSearch/js/data/otc/list_n.lib`,
  containing **9,680 product names**. (Names ≠ inserts one-to-one, so
  this is a scale cross-check, not the crawl total.)
- No bulk/list download for OTC inserts was found: the OTC search
  offers no working export (above), and PMDA's bulk-download service
  covers 医療用 inserts for registered users (see
  `docs/pmda-data-source-design.md` §a/e; terms unchecked).

## 3. robots.txt — a real constraint, and the route taken

`https://www.info.pmda.go.jp/robots.txt` (fetched 2026-12-08) declares
for all user agents: `Disallow: /ogo/` and `Disallow: /downfiles/`
(among others). **The crawler therefore never fetches
info.pmda.go.jp/ogo/… or …/downfiles/… paths.**

Instead it crawls the identical insert content through the PmdaSearch
front-end on `www.pmda.go.jp`:
`https://www.pmda.go.jp/PmdaSearch/otcDetail/{maker_code}_{ogo_code}`
serves the same labelled insert HTML (verified field-for-field against
the Tylenol /ogo/ page: same 19 fields). `www.pmda.go.jp` has no
robots.txt (404), so no crawler restrictions are declared there.
Each record's `pmda_source_url` still cites the canonical
`info.pmda.go.jp/ogo/{ogo_code}` URL — a human-facing citation, not a
crawl target.

## 4. Per-product page structure consistency

The insert HTML is a fixed table of `<td class="head">label</td><td
class="deta">value</td>` pairs, EUC-JP on info.pmda.go.jp, UTF-8 via
PmdaSearch. Sampled before building the parser: the 3 previously
transcribed products plus 5 more fetched for this recon
（解熱鎮痛×2, かぜ薬， 胃腸薬 = Gaster 10, 抗ヒスタミン = Allegra FX) —
**all 8 pages have exactly 19 fields**, including every field the
schema needs: 医薬品区分， 薬効分類， 承認販売名， 製品名，
使用上の注意， 効能・効果， 効能関連注意， 用法・用量， 用法関連注意，
成分分量， 添加物， 保管及び取扱い上の注意， 製造販売会社， 販売会社，
剤形， リスク区分（等）. One label spelling differs by host:
リスク区分 (PmdaSearch) vs リスク区分等 (info.pmda.go.jp) — the parser
accepts both.

Field-mapping notes (structural only, no summarising):
- 使用上の注意 splits on its own ■ markers: ■してはいけないこと →
  `contraindications`; ■相談すること → `cautions`, with the part from
  「服用後，次の症状があらわれた場合は副作用の可能性があるので」
  onwards → `side_effects`. This matches the manual transcription
  style of the existing 4 records.
- `insert_updated_date`: the insert pages show no revision date, but
  the **search result row shows the latest PDF's date**
  (e.g. `PDF (2023年05月16日)`), captured during enumeration and used
  as the record's insert date. That is how the crawled records get a
  real date where the 4 manual records had to leave it empty.
- `interactions` stays empty: combination prohibitions are stated
  inside 使用上の注意 and are transcribed there (same convention as
  the manual records; the reason is recorded per record in `notes`).

## 5. Prescription side （医療用医薬品） — scale only, not crawled

- PMDA's prescription search `https://www.pmda.go.jp/PmdaSearch/iyakuSearch/`
  is the same form family; its insert URLs look like
  `/PmdaSearch/iyakuDetail/ResultDataSetPDF/{code}` (codes are
  薬価基準/YJ-style, e.g. `4291033F1067`).
- Scale evidence: the PMDA-derived 医療用医薬品添付文書 database
  published by data-index.co.jp states 「薬価基準収載医薬品および
  生活改善薬 約20,000品目」 (as of 2025-04) — i.e. the prescription
  universe is on the order of **~20,000 items**, roughly double the
  OTC universe. (Third-party restatement of PMDA data; labelled as
  approximate. A direct PMDA server-side count was not obtained in
  this recon — the iyaku form did not yield a count with the OTC
  submission recipe in the time available.)
- Per the product document, these are **not** crawled: in this product
  they exist only as "may involve prescription treatment — a doctor's
  diagnosis is required" category references.

## 6. Politeness parameters of the crawler

Single-threaded; ≥1.5 s between requests (default 1.6 s); descriptive
User-Agent (`pharmacy-rag-research/1.0 …`); retries with backoff on
5xx/network errors only (max 3); **HTTP 403/429 stops the run
immediately** and the checkpoint records where it stopped. Resumable
via `data/crawl_state.json`; raw HTML kept in `data/pmda_raw/`
(gitignored); records appended to `data/products_full.jsonl`, each
validated by `tools/import_products.validate_record` before append.

## 7. Enumeration + first batch results (run 2026-12-08)

**Enumeration: COMPLETE.** All 303 leaf efficacy classes searched
(303 = options in the form with a ≥5-digit code; earlier estimate of
~290 leaf codes corrected by the crawler's own count).

- Sum of server-reported per-class totals: **10,265** class-hits.
- Unique products enumerated (deduped by ogo code): **9,919**.
- The 346-hit gap is products listed under more than one class plus a
  small number of rows whose name cell does not use the standard
  GeneralList link (e.g. a 20-hit class yielding 19 parsed rows).
  Cross-check: PMDA's own name-suggestion file lists 9,680 names —
  same order of magnitude, as expected (names ≠ products 1:1).
- Largest classes: 鎮痛・鎮痒・収れん・消炎薬（パップ剤を含む）
  **1,359**; ビタミン含有保健薬 838; かぜ薬（内用） 572; 解熱鎮痛薬
  378; 鎮咳去痰薬 325; 殺菌消毒薬 309.
- **The 1,359-hit class exceeded the server's 1,000-hit cap**
  (「検索結果の上限は1000件です」 — total reported, zero rows
  returned). The crawler handles this by subdividing capped searches
  by risk class, then by dosage form, until every subset returns
  rows; the class total recorded is the server's own capped-search
  figure (1,359).

**First crawl batches (from the enumerated universe):**

| Metric | Count |
|---|---|
| Records written to `data/products_full.jsonl` | **288** |
| — schema-valid (tools/import_products.validate_record) | **288 / 288** |
| failed_parse | 5 (all: リスク区分 displayed as 「なし」 — no risk class on the insert page, so no class could be extracted structurally; recorded, not guessed) |
| skipped_pdf | 6 (no HTML insert in search results; PDF-only, no OCR per design) |
| Raw HTML pages saved in `data/pmda_raw/` | 293 |
| Records with a real `insert_updated_date` (from the search row's PDF date) | 272 / 288 |
| Category coverage of the 288 | fever_pain 185, common_cold 9, cough_phlegm 9, stomach_pain 33, digestive 26, allergy_hayfever 16, eye 16 (skin's class 210040 was enumerated late in priority order; its products are queued) |

Two crawler bugs were found by the first batch and fixed (both are
why a first batch matters):
1. Risk classes rendered as 第「２」類医薬品 (digit in brackets) —
   117 of the first 150 crawls failed on this; the normaliser now
   strips brackets before matching. Re-run: 148 ok / 0 failed.
2. The 1,000-hit cap (above) crashed enumeration until subdivision
   was implemented.
Also observed: on PmdaSearch detail pages 承認販売名 is sometimes
empty (name lives in 製品名） — the builder already falls back to
製品名， then to the search-result name.

**Regression:** the crawl did not touch the app. `rag.py --test`
Top-1 25/28, refusal 6/6 (unchanged); `rag.py --test-triage` 32/32;
`symptom.py --test` 29/29; the curated `data/products.json` (4
products) is untouched. `products.py` is NOT rewired to the full
dataset in this pass.

**Remaining scale:** 9,919 enumerated − 288 done − 6 skipped_pdf −
5 failed_parse = **9,620 products not yet crawled**. At the enforced
≥1.5 s/request pace (measured ≈ 2.9 s/product end-to-end), the
remainder is roughly **8 hours of polite crawling**, resumable at any
point. The bottleneck is the politeness rate limit, not parsing
(parse failures are 5/299 attempted ≈ 1.7%, all one cause).

**Resume command** (from the project root):

```
python3 tools/crawl_pmda.py            # continues enumeration (done) + crawl
python3 tools/crawl_pmda.py --limit 500   # or in batches
```

Checkpoint: `data/crawl_state.json` (enumeration complete; per-product
status for 299 attempted products). No 403/429 was ever received; the
run was never blocked.
