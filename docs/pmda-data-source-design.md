# PMDA Data-Source Design — Pharmacy RAG V3 (new positioning)

Status: design document, 2026-12-07. No production data has been ingested
yet. The 5 records in `data/products.sample.json` are category-level
bootstrap placeholders whose medical fields are intentionally empty.

Positioning this design serves (set by the user, 2026-12-07): a
multilingual fuzzy symptom-search tool for **foreign users in Japan**.
The user types symptoms in their own language (JP/EN/ZH at launch); the
system retrieves **officially registered drug information as reference
only** — what kind of medicine is registered for such symptoms, whether
it is obtained at a pharmacy or only through a hospital, and the drug's
official label information (indications, label dosage, contraindications,
side effects). It is **not** medical guidance: no diagnosis, no personal
recommendation. Symptom red flags are handled before retrieval by
`triage.py` (see `tests/test-report-v3-triage.md`).

---

## (a) Authoritative sources — what exists, where, and what each provides

There is **no single official website that lists every drug that can be
bought and sold in Japan in one search**. The official landscape is:

### PMDA (独立行政法人医薬品医療機器総合機構, Pharmaceuticals and Medical Devices Agency)

One agency, but **two separate search systems** under `pmda.go.jp`:

| System | URL | Covers | Provides |
|---|---|---|---|
| 医療用医薬品 (medical-use / prescription drugs) search | https://www.pmda.go.jp/PmdaSearch/iyakuSearch/ | Prescription drugs (excluding in-vitro diagnostics) | Electronic package inserts (電子添付文書) in web/PDF/SGML form, 患者向医薬品ガイド (patient guides), インタビューフォーム, review reports (審査報告書), safety documents (安全性速報, DSU). Searchable by product/generic name, efficacy class, indications, contraindication wording. |
| 一般用医薬品・要指導医薬品 (OTC / guidance-required drugs) search | https://www.pmda.go.jp/PmdaSearch/otcSearch/ | OTC drugs (第1類/第2類/第3類) and 要指導医薬品 | Electronic package inserts for OTC products, user guides (使用者向医薬品ガイド) where they exist, revision histories. Searchable by product name, ingredient, efficacy, risk class. |

Useful PMDA mechanics for curation:

- Each product's outer-box GTIN barcode maps to a stable redirect page
  for its electronic insert:
  `https://www.pmda.go.jp/PmdaSearch/bookSearch/01/{GTIN14}` and a
  related-information page `https://www.pmda.go.jp/PmdaSearch/rdSearch/01/{GTIN14}?user=1`.
  These are the preferred **per-record citation URLs** (`pmda_source_url`)
  once a concrete product (with a known GTIN) is curated.
- PMDA publishes lists of **recently updated inserts** (一ヶ月以内に更新
  された添付文書情報) on both systems — the revision-detection hook used
  in section (d).
- PMDA also runs a bulk-download service for medical-use inserts
  (医療用医薬品添付文書一括ダウンロード) for registered users; whether
  and how it may be used is a terms question, not assumed here (see (e)).

### MHLW (厚生労働省, Ministry of Health, Labour and Welfare) — separate lists

PMDA does not decide classifications or prices; MHLW publishes those as
separate lists, on `mhlw.go.jp`:

| List | URL | What it decides |
|---|---|---|
| 要指導医薬品一覧 (guidance-required drugs list) | https://www.mhlw.go.jp/stf/seisakunitsuite/bunya/yoshidoiyakuhin.html | Which ingredients/products are 要指導医薬品 (pharmacist face-to-face guidance required, no online sale), with approval dates and legal basis. Source of truth for `risk_class = 要指導`. |
| 薬価基準収載品目リスト (NHI drug price list) | Published by MHLW with each 薬価改定 (drug-price revision) as downloadable files from mhlw.go.jp | The official reimbursement price of prescription drugs. Relevant only as reference metadata for 医療用 items; this system never displays prices as purchase guidance. |
| 一般用医薬品の区分 (risk classification by ingredient) | MHLW notifications (告示) under the 薬機法 | Which ingredients fall into 第1類 / 指定第2類 / 第2類 / 第3類. Source of truth for OTC `risk_class` when an insert is ambiguous. |

**Consequence for the design:** a product record's facts come from the
PMDA insert (content), its classification cross-checked against MHLW
lists (class), and the two are cited separately. Neither source says
anything about a specific pharmacy's stock — "can be obtained" in this
system always means the legal channel (pharmacy / pharmacist-required /
prescription-only), never availability at a store.

## (b) Scope decision — V1 of the new positioning

- **In scope: OTC only** — 一般用医薬品 (第1類/第2類/第3類) and
  要指導医薬品, curated category by category, starting with the five
  categories in `data/products.sample.json` (fever/pain, combination
  cold, cough/expectorant, stomach, allergy/hay-fever).
- **Prescription drugs (医療用医薬品) appear only as category-level
  references of the form "symptoms like these may involve prescription
  treatment — a doctor's diagnosis is required"** (`how_to_obtain =
  hospital_prescription_only`). They are **never** presented as products
  a user can obtain, never with a suggested product name as a
  recommendation, and the triage layer routes red-flag symptoms to care
  before any of this is shown.
- Out of scope for V1: prices, pharmacy stock/availability, online
  purchase links, personal dosage calculation, drug-interaction checking
  for an individual's medication list (the insert's 併用注意 text is
  shown as label information only).

## (c) Field mapping — PMDA insert section → product schema field

Schema: `data/product_schema.json`. Mapping (OTC insert section names;
medical-use inserts use the newer numbered format, noted where different):

| PMDA package-insert section | Schema field | Notes |
|---|---|---|
| 販売名 | `name_jp` | Registered product name, verbatim. |
| 製造販売業者 | `maker` | Marketing authorisation holder. |
| リスク区分 (OTC) / 処方箋医薬品の表示 (医療用) | `risk_class` | Cross-check 要指導 against the MHLW list (a). |
| (derived from risk_class + 薬機法 sales rules) | `how_to_obtain` | 要指導/第1類 → `pharmacy_pharmacist_required`; 第2類/第3類 → `pharmacy`; 医療用 → `hospital_prescription_only`. |
| 効能・効果 (医療用: 効能又は効果) | `indications` | Label text only. Never reworded into a recommendation. |
| 用法・用量 (医療用: 用法及び用量) | `label_dosage_text` | The registered dosage **as printed**. Shown to users as "the label says", never as "you should take". The refusal gate still blocks personal dosage questions. |
| 禁忌 / してはいけないこと | `contraindications` | For OTC inserts the してはいけないこと section is the primary source. |
| 使用上の注意 (相談すること, その他の注意) | `cautions` | Includes pregnancy/breastfeeding and consult-a-pharmacist items — these also feed the CAUTION triage messaging. |
| 副作用 | `side_effects` | Verbatim section content (may be long; truncation, if any, must be marked). |
| 使用上の注意 > 併用注意 / 飲み合わせ | `interactions` | Empty string when the insert has no such content. |
| 保管及び取扱い上の注意 / 貯蔵方法 | `storage` | |
| (curated by us, not from the insert) | `symptom_tags {jp, en, zh}` | Colloquial symptom words in the three launch languages, e.g. 発熱 / fever / 发烧. This is the fuzzy-search surface; it is our editorial content, reviewed with the record. |
| PMDA product page (GTIN redirect preferred) | `pmda_source_url` | Per-record citation, displayed with every answer. |
| 添付文書の改訂年月 | `insert_updated_date` | Displayed with the record so users can see how current the label is. |
| (workflow field) | `review_status` | `draft` until a pharmacist has checked the transcription; see (d). |
| (workflow field) | `source_status` | `pmda_insert` once transcribed from PMDA; `sample_placeholder` for bootstrap records. The importer refuses `pharmacist_reviewed` unless this is `pmda_insert`. |

## (d) Ingestion pipeline design

Manual/semi-automated by design — no bulk scraping (see (e)):

1. **Select** — pick one category; from the PMDA OTC search, list the
   registered products a pharmacist advisor considers representative.
   Record the PMDA search date.
2. **Transcribe** — for each product, open its electronic insert on PMDA
   and copy the sections per the mapping in (c) into a record
   (`source_status = pmda_insert`, `review_status = draft`). Transcription
   is verbatim for medical fields; translation of `name_en` and the
   symptom tags is editorial and marked as ours.
3. **Cross-check classification** — verify `risk_class` against the
   insert's own表示 and, for 要指導 items, the MHLW 要指導医薬品一覧.
4. **Validate** — run `tools/import_products.py`: schema rules, enum and
   URL checks, consistency checks (e.g. 医療用 must be
   prescription-only). Invalid records cannot proceed.
5. **Pharmacist review gate (hard gate)** — a pharmacist checks the
   transcription against the insert (dosage and contraindication fields
   character-checked) and only then sets `review_status =
   pharmacist_reviewed`. The importer **refuses to emit** any other
   record into a knowledge-base output, so unreviewed content cannot
   reach the engine even by accident.
6. **Publish** — importer converts reviewed records to knowledge.json
   entries (出典 line includes the PMDA URL and insert revision date);
   a human reviews the generated file before it replaces the live KB.
7. **Update cadence** — monthly: check PMDA's recently-updated-insert
   lists for every live product's name; if an insert was revised, set
   the record back to `draft`, re-transcribe the changed sections,
   re-run steps 4–6. Records whose insert revision date is older than
   the last check date are flagged in the validation report process.
   Classification changes are picked up from the MHLW lists on the same
   cadence.

## (e) Legal / caution notes (stated honestly)

- PMDA inserts and MHLW lists are **public reference information**
  published for patients and professionals. This system **cites the PMDA
  product page on every record and displays the insert's revision date**,
  so any user can verify any field against the official source in one
  click.
- **No scraping permission is claimed and no official endorsement is
  claimed or implied.** The pipeline in (d) is deliberately manual /
  semi-automated curation of individual records. Before any automated
  collection (including PMDA's bulk-download service) is used, its terms
  must be checked and, if unclear, PMDA/MHLW asked — that check has NOT
  been done yet and is an open item, not an assumption.
- Label information is shown **as general reference information about a
  product**. Presenting a label's registered dosage is not a personal
  dosage recommendation; the system's refusal gate (personal diagnosis /
  personal dosage) and triage layer (red-flag symptoms) stay in front of
  all product information, in code.
- This design is an engineering document, not legal advice. A production
  launch in Japan would need review under the 薬機法 (advertising and
  sales-information rules for medicines) by a qualified professional.

## Importer validation run (2026-12-07)

Command: `python3 tools/import_products.py data/products.sample.json --kb-out <tmp>`

```
Validating 5 record(s) from data/products.sample.json
  [HELD]  CAT-FEVER-PAIN-ACETAMINOPHEN: valid, but review_status=draft -> NOT emitted (pharmacist review gate)
  [HELD]  CAT-COLD-COMBINATION: valid, but review_status=draft -> NOT emitted (pharmacist review gate)
  [HELD]  CAT-COUGH-EXPECTORANT: valid, but review_status=draft -> NOT emitted (pharmacist review gate)
  [HELD]  CAT-STOMACH: valid, but review_status=draft -> NOT emitted (pharmacist review gate)
  [HELD]  CAT-ALLERGY-ANTIHISTAMINE: valid, but review_status=draft -> NOT emitted (pharmacist review gate)
Summary: 5 valid, 5 held at review gate, 0 invalid, 0 convertible to KB entries
```

This is the intended bootstrap state: the schema and the gate work, and
zero medical content can flow to the engine until real PMDA transcription
plus pharmacist review happens. A negative test (missing field, invalid
enum value, a record falsely marked `pharmacist_reviewed` while still
`sample_placeholder`) was also run: the importer rejected both records
with specific errors and exit code 1.
