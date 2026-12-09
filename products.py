#!/usr/bin/env python3
"""PMDA product index — Pharmacy RAG V5 (2026-12-07), full-dataset
wiring 2026-12-09.

Loads real product records transcribed verbatim from the official PMDA
package-insert pages (see docs/pmda-data-source-design.md and
tools/import_products.py for the curation pipeline) from TWO sources:

  1. data/products.json — the small hand-curated set (4 products,
     transcribed and checked by hand). These take precedence.
  2. data/products_full.jsonl — the crawler output
     (tools/crawl_pmda.py): one JSON record per line, appended while
     the crawl runs. Records are deduplicated against the curated set
     (and each other) by PMDA product identity — the ogo code in
     ``pmda_source_url`` — so a product that exists in both sources is
     served once, in its curated form.

The loader caches on (path, size, mtime) of both files, so a running
server picks up newly crawled records without a restart.

Access rules:
  - Only importable tiers are exposed: review_status in
    ("pmda_transcribed", "pharmacist_reviewed"). Draft/placeholder
    records never leave this module.
  - Every record returned here carries the review-pending label fields
    (``review_pending`` + ``review_label``) when it is pmda_transcribed,
    so every downstream surface (Streamlit card, API response, agent
    trace answer) displays "transcribed from the official PMDA package
    insert — pharmacist review pending" together with the source URL
    and insert date. Surfaces must not strip these fields.

The records join the knowledge layer in two ways:
  1. tools/import_products.py converts them to KB entries
     (data/knowledge-products.json) in knowledge.json format.
  2. This module is the structured index symptom.py / agent.py query
     for per-product official fields (indications, label dosage,
     contraindications, side effects) by symptom category
     (``category_ids``) or by free-text product search (TF-IDF over
     names + symptom tags + indications, reusing rag.TfidfIndex).
"""
import json
import os
import re
import sys

BASE = os.path.dirname(os.path.abspath(__file__))
PRODUCTS_PATH = os.path.join(BASE, "data", "products.json")
FULL_PRODUCTS_PATH = os.path.join(BASE, "data", "products_full.jsonl")

sys.path.insert(0, BASE)
import rag  # noqa: E402  (reuse TfidfIndex — no duplicated TF-IDF)

IMPORTABLE_TIERS = ("pmda_transcribed", "pharmacist_reviewed")

REVIEW_PENDING_LABEL = (
    "Transcribed from the official PMDA package insert — pharmacist "
    "review pending. / PMDA公式の電子添付文書から転記した情報です"
    "（薬剤師レビュー未了）。出典リンク先の原文で必ずご確認ください。"
)
NO_DATE_TEXT = "not displayed on the PMDA source page / 出典ページに表示なし"


_CODE_RE = re.compile(r"([A-Z]\d{10}(?:_\d+)+)")


def _identity_key(rec):
    """Product identity for dedupe: the PMDA ogo code carried in the
    source URL (e.g. J0601013063_05_01). The curated records and the
    crawler records for the same product share this code even though
    their record ids differ (PRD-0001 vs PMDA-J0601013063-05-01).
    Falls back to the record id when no code is parseable."""
    m = _CODE_RE.search(rec.get("pmda_source_url") or "")
    return m.group(1) if m else rec.get("id", "")


def _read_curated():
    if not os.path.exists(PRODUCTS_PATH):
        return []
    with open(PRODUCTS_PATH, encoding="utf-8") as f:
        records = json.load(f)
    return [r for r in records if r.get("review_status") in IMPORTABLE_TIERS]


def _read_crawled():
    """Crawler records from products_full.jsonl. The file is appended
    to while the crawl runs, so a malformed trailing line (partial
    write) is skipped rather than failing the whole load."""
    if not os.path.exists(FULL_PRODUCTS_PATH):
        return []
    out = []
    with open(FULL_PRODUCTS_PATH, encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            try:
                r = json.loads(line)
            except json.JSONDecodeError:
                continue
            if r.get("review_status") in IMPORTABLE_TIERS:
                out.append(r)
    return out


def _files_signature():
    sig = []
    for path in (PRODUCTS_PATH, FULL_PRODUCTS_PATH):
        try:
            st = os.stat(path)
            sig.append((path, st.st_size, st.st_mtime_ns))
        except OSError:
            sig.append((path, None, None))
    return tuple(sig)


_CACHE = {"sig": None, "records": None}


def load_products():
    """All importable product records, raw form: the curated set first
    (data/products.json), then the crawled set (data/products_full.jsonl),
    deduplicated by PMDA product identity with curated records taking
    precedence over crawled duplicates of the same product.

    Cached on the files' (size, mtime) signature; a growing crawl file
    is picked up on the next call after it changes.
    """
    sig = _files_signature()
    if _CACHE["sig"] == sig and _CACHE["records"] is not None:
        return _CACHE["records"]
    merged = []
    seen = set()
    for rec in _read_curated() + _read_crawled():
        key = _identity_key(rec)
        if key in seen:
            continue
        seen.add(key)
        merged.append(rec)
    _CACHE["sig"] = sig
    _CACHE["records"] = merged
    return merged


def public_product(rec):
    """The display-safe shape of one product record.

    Keeps the official insert fields verbatim and attaches the mandatory
    provenance block (review status, label, source URL, insert date).
    ``notes`` (internal curation notes) is deliberately NOT exposed.
    """
    pending = rec.get("review_status") == "pmda_transcribed"
    return {
        "id": rec["id"],
        "name_jp": rec["name_jp"],
        "name_en": rec["name_en"],
        "maker": rec["maker"],
        "risk_class": rec["risk_class"],
        "how_to_obtain": rec["how_to_obtain"],
        "category_ids": rec.get("category_ids", []),
        "indications": rec["indications"],
        "label_dosage_text": rec["label_dosage_text"],
        "contraindications": rec["contraindications"],
        "cautions": rec["cautions"],
        "side_effects": rec["side_effects"],
        "interactions": rec["interactions"],
        "storage": rec["storage"],
        "pmda_source_url": rec["pmda_source_url"],
        "insert_updated_date": rec["insert_updated_date"] or None,
        "insert_date_display": rec["insert_updated_date"] or NO_DATE_TEXT,
        "review_status": rec["review_status"],
        "review_pending": pending,
        "review_label": REVIEW_PENDING_LABEL if pending else "",
        "source_status": rec["source_status"],
    }


def products_for_category(category_id):
    """Public products mapped to one symptom category id."""
    return [public_product(r) for r in load_products()
            if category_id in r.get("category_ids", [])]


_INDEX = None
_INDEX_SIG = None


def _product_docs(records):
    docs = []
    for r in records:
        tags = []
        for lang in ("jp", "en", "zh"):
            tags.extend(r["symptom_tags"].get(lang, []))
        docs.append({
            "id": r["id"],
            "title": f"{r['name_jp']} {r['name_en']}",
            "tags": tags,
            "content": (f"{r['name_jp']} {r['name_en']} {r['maker']} "
                        f"{' '.join(tags)} {r['indications']}"),
        })
    return docs


def get_product_index():
    """TF-IDF index over the served products; rebuilt whenever the
    underlying files change (same signature as load_products' cache),
    so newly crawled products become searchable without a restart."""
    global _INDEX, _INDEX_SIG
    records = load_products()
    if _INDEX is None or _INDEX_SIG != _CACHE["sig"]:
        _INDEX = rag.TfidfIndex(_product_docs(records))
        _INDEX_SIG = _CACHE["sig"]
    return _INDEX


PRODUCT_SCORE_THRESHOLD = 0.05


def search_products(query, top_k=3):
    """Free-text product search (product name, ingredient, symptom tag).

    Returns public products ranked by the shared TF-IDF index; scores
    below PRODUCT_SCORE_THRESHOLD are dropped so unrelated queries
    return [] instead of noise.
    """
    records = {r["id"]: r for r in load_products()}
    if not records:
        return []
    hits = get_product_index().search(query, top_k=top_k)
    out = []
    for score, doc in hits:
        if score >= PRODUCT_SCORE_THRESHOLD:
            p = public_product(records[doc["id"]])
            p["score"] = round(float(score), 4)
            out.append(p)
    return out


def get_product(product_id):
    for r in load_products():
        if r["id"] == product_id:
            return public_product(r)
    return None


def find_product_by_name(text):
    """First product whose JP/EN name literally appears in ``text``.

    Blank names never match: crawled records carry an empty ``name_en``
    (the PMDA insert pages give the Japanese name only), and ``""`` is a
    substring of every string — without the guard, every question would
    "name" the first crawled product.
    """
    low = text.lower()
    for r in load_products():
        name_jp = (r.get("name_jp") or "").strip()
        name_en = (r.get("name_en") or "").strip().lower()
        if (name_jp and name_jp in text) or (name_en and name_en in low):
            return public_product(r)
    return None


if __name__ == "__main__":
    records = load_products()
    curated = _read_curated()
    print(f"served products: {len(records)} "
          f"(curated {len(curated)}, crawled {len(records) - len(curated)} "
          "after identity dedupe)")
    for p in [public_product(r) for r in records[:10]]:
        print(f"{p['id']}  {p['name_jp']} / {p['name_en']}  {p['risk_class']}  "
              f"cats={p['category_ids']}  pending={p['review_pending']}")
    if len(records) > 10:
        print(f"... and {len(records) - 10} more")
