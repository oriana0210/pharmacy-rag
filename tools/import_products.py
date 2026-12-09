#!/usr/bin/env python3
"""Import PMDA-sourced product records into the Pharmacy RAG knowledge base.

Usage:
    python3 tools/import_products.py data/products.sample.json
    python3 tools/import_products.py data/products.json --kb-out knowledge-products.json

What it does (stdlib only):
  1. Validates every record against the rules in data/product_schema.json
     (required fields, string/array types, risk_class / how_to_obtain /
     review_status / source_status enums, PMDA URL and date formats).
  2. Prints a validation report (per record: OK / errors / warnings).
  3. Converts records into the knowledge.json entry format
     (id/title/category/tags/content) so rag.py can index them. Two tiers
     are emitted (V5, 2026-12-07):
       - pharmacist_reviewed: fully reviewed, no extra label.
       - pmda_transcribed: transcribed verbatim from the official PMDA
         insert but NOT yet pharmacist-reviewed. Emitted WITH a visible
         "transcribed from the official PMDA package insert — pharmacist
         review pending" label baked into the entry content, plus the
         source URL; every UI/API surface must show the same label.
     Draft records are reported as HELD and never written to a live
     output: no untranscribed medical content can reach the engine.

This tool never fetches anything from the network and never modifies
knowledge.json itself; --kb-out writes a separate file for human review.
"""
import argparse
import json
import os
import re
import sys

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCHEMA_PATH = os.path.join(BASE, "data", "product_schema.json")

HOW_TO_OBTAIN_TEXT = {
    "pharmacy_pharmacist_required": "薬局で購入できます（要指導医薬品・第1類医薬品は薬剤師の説明が必要です）。Available at a pharmacy; a pharmacist's explanation is required for this class.",
    "pharmacy": "薬局・ドラッグストアで購入できます。Available at pharmacies and drugstores.",
    "hospital_prescription_only": "医療用医薬品です。医師の診察と処方箋が必要です。Prescription only — a doctor's consultation and prescription are required.",
}

FALLBACK = {
    "risk_class": ["要指導", "第1類", "第2類", "第3類", "医療用"],
    "how_to_obtain": ["pharmacy_pharmacist_required", "pharmacy",
                      "hospital_prescription_only"],
    "review_status": ["draft", "pmda_transcribed", "pharmacist_reviewed"],
    "source_status": ["pmda_insert", "sample_placeholder"],
    "required": ["id", "name_jp", "name_en", "maker", "risk_class",
                 "how_to_obtain", "indications", "label_dosage_text",
                 "contraindications", "cautions", "side_effects",
                 "interactions", "storage", "symptom_tags",
                 "pmda_source_url", "insert_updated_date",
                 "review_status", "source_status"],
}


def load_enums():
    """Read enum/required lists from the JSON Schema (single source)."""
    try:
        with open(SCHEMA_PATH, encoding="utf-8") as f:
            schema = json.load(f)
        props = schema["properties"]
        return {
            "risk_class": props["risk_class"]["enum"],
            "how_to_obtain": props["how_to_obtain"]["enum"],
            "review_status": props["review_status"]["enum"],
            "source_status": props["source_status"]["enum"],
            "required": schema["required"],
        }
    except Exception:
        return FALLBACK


ENUMS = load_enums()
DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
PMDA_URL_RE = re.compile(r"^https://(www\.)?(pmda\.go\.jp|info\.pmda\.go\.jp)/")
ID_RE = re.compile(r"^[A-Z0-9][A-Z0-9-]*$")
STRING_FIELDS = ["name_jp", "name_en", "maker", "indications",
                 "label_dosage_text", "contraindications", "cautions",
                 "side_effects", "interactions", "storage",
                 "pmda_source_url", "insert_updated_date"]


def validate_record(rec):
    """Return (errors, warnings) for one record dict."""
    errors, warnings = [], []
    if not isinstance(rec, dict):
        return ["record is not a JSON object"], []
    for field in ENUMS["required"]:
        if field not in rec:
            errors.append(f"missing required field: {field}")
    if errors:
        return errors, warnings
    for field in STRING_FIELDS:
        if not isinstance(rec[field], str):
            errors.append(f"{field} must be a string")
    if not ID_RE.match(str(rec.get("id", ""))):
        errors.append("id must match ^[A-Z0-9][A-Z0-9-]*$")
    for field in ("risk_class", "how_to_obtain", "review_status", "source_status"):
        if rec[field] not in ENUMS[field]:
            errors.append(f"{field}={rec[field]!r} not in {ENUMS[field]}")
    if not PMDA_URL_RE.match(str(rec.get("pmda_source_url", ""))):
        errors.append("pmda_source_url must be an https:// pmda.go.jp URL")
    date = rec.get("insert_updated_date", "")
    if date and not DATE_RE.match(date):
        errors.append("insert_updated_date must be YYYY-MM-DD or empty")
    tags = rec.get("symptom_tags")
    if not isinstance(tags, dict) or any(
            not isinstance(tags.get(lang), list) for lang in ("jp", "en", "zh")):
        errors.append("symptom_tags must be an object with jp/en/zh arrays")
    if rec.get("risk_class") == "医療用" and rec.get("how_to_obtain") != "hospital_prescription_only":
        errors.append("risk_class 医療用 requires how_to_obtain=hospital_prescription_only")
    if rec.get("risk_class") in ("要指導", "第1類") and rec.get("how_to_obtain") == "pharmacy":
        warnings.append("要指導/第1類 normally requires pharmacist involvement; "
                        "how_to_obtain=pharmacy looks inconsistent — verify")
    if rec.get("review_status") == "pharmacist_reviewed":
        if rec.get("source_status") != "pmda_insert":
            errors.append("pharmacist_reviewed records must have source_status=pmda_insert")
        if not date:
            errors.append("pharmacist_reviewed records must carry insert_updated_date")
        if not rec.get("indications") or not rec.get("label_dosage_text"):
            errors.append("pharmacist_reviewed records must have indications and label_dosage_text transcribed")
    if rec.get("review_status") == "pmda_transcribed":
        if rec.get("source_status") != "pmda_insert":
            errors.append("pmda_transcribed records must have source_status=pmda_insert")
        if not rec.get("indications") or not rec.get("label_dosage_text"):
            errors.append("pmda_transcribed records must have indications and label_dosage_text transcribed from PMDA")
        if rec.get("pmda_source_url", "").rstrip("/") in (
                "https://www.pmda.go.jp/PmdaSearch/otcSearch",
                "https://www.pmda.go.jp/PmdaSearch/iyakuSearch"):
            errors.append("pmda_transcribed records must cite the product's own PMDA page, not a search top page")
        if not date:
            warnings.append("insert_updated_date empty — acceptable only when the PMDA "
                            "source page displays no revision date (verify, never guess)")
    cats = rec.get("category_ids")
    if cats is not None and (not isinstance(cats, list)
                             or any(not isinstance(c, str) for c in cats)):
        errors.append("category_ids must be an array of strings when present")
    if rec.get("source_status") == "sample_placeholder" and (
            rec.get("label_dosage_text") or rec.get("contraindications")):
        warnings.append("sample_placeholder with medical content filled in — "
                        "it must stay placeholder until transcribed from PMDA")
    return errors, warnings


REVIEW_PENDING_LABEL = (
    "【収録ステータス】この情報はPMDA公式の電子添付文書から転記したものです"
    "（薬剤師レビュー未了）。Transcribed from the official PMDA package "
    "insert — pharmacist review pending."
)


def to_kb_entry(rec):
    """Convert one importable product record (pharmacist_reviewed or
    pmda_transcribed) to knowledge.json format."""
    parts = []
    if rec["review_status"] == "pmda_transcribed":
        parts.append(REVIEW_PENDING_LABEL)
    if rec["indications"]:
        parts.append("【効能・効果】" + rec["indications"])
    if rec["label_dosage_text"]:
        parts.append("【用法・用量（添付文書の記載）】" + rec["label_dosage_text"])
    if rec["contraindications"]:
        parts.append("【禁忌・してはいけないこと】" + rec["contraindications"])
    if rec["cautions"]:
        parts.append("【使用上の注意】" + rec["cautions"])
    if rec["side_effects"]:
        parts.append("【副作用】" + rec["side_effects"])
    if rec["interactions"]:
        parts.append("【飲み合わせ】" + rec["interactions"])
    if rec["storage"]:
        parts.append("【保管】" + rec["storage"])
    parts.append("【入手方法】" + HOW_TO_OBTAIN_TEXT[rec["how_to_obtain"]])
    date_txt = rec["insert_updated_date"] or "出典ページに表示なし (not displayed on source page)"
    parts.append(f"出典: PMDA 電子添付文書 {rec['pmda_source_url']}"
                 f"（改訂: {date_txt}）。"
                 "これは一般情報です。個別の判断は薬剤師・医師にご相談ください。")
    tags = []
    for lang in ("jp", "en", "zh"):
        tags.extend(rec["symptom_tags"].get(lang, []))
    tags.extend([rec["risk_class"], rec["name_en"], "pmda_product"])
    tags.extend(rec.get("category_ids", []))
    return {
        "id": rec["id"],
        "title": f"{rec['name_jp']} {rec['name_en']}",
        "category": "drug-product",
        "tags": tags,
        "content": "\n".join(parts),
    }


def main(argv=None):
    ap = argparse.ArgumentParser(description="Validate PMDA product records and convert reviewed ones to KB entries.")
    ap.add_argument("input", help="products JSON file (list of records)")
    ap.add_argument("--kb-out", help="write converted KB entries (pharmacist_reviewed + pmda_transcribed) to this file")
    args = ap.parse_args(argv)

    with open(args.input, encoding="utf-8") as f:
        records = json.load(f)
    if not isinstance(records, list):
        print("ERROR: input must be a JSON list of records")
        return 2

    print(f"Validating {len(records)} record(s) from {args.input}")
    n_valid = n_held = n_invalid = 0
    n_reviewed = n_transcribed = 0
    kb_entries = []
    for rec in records:
        rid = rec.get("id", "<no id>") if isinstance(rec, dict) else "<not an object>"
        errors, warnings = validate_record(rec)
        for w in warnings:
            print(f"  [WARN]  {rid}: {w}")
        if errors:
            n_invalid += 1
            for e in errors:
                print(f"  [ERROR] {rid}: {e}")
            continue
        n_valid += 1
        if rec["review_status"] == "pharmacist_reviewed":
            kb_entries.append(to_kb_entry(rec))
            n_reviewed += 1
            print(f"  [OK]    {rid}: valid, pharmacist_reviewed -> convertible")
        elif rec["review_status"] == "pmda_transcribed":
            kb_entries.append(to_kb_entry(rec))
            n_transcribed += 1
            print(f"  [OK]    {rid}: valid, pmda_transcribed -> convertible WITH "
                  "review-pending label (pharmacist review still pending)")
        else:
            n_held += 1
            print(f"  [HELD]  {rid}: valid, but review_status={rec['review_status']} "
                  "-> NOT emitted (review gate)")
    print(f"Summary: {n_valid} valid, {n_held} held at review gate, "
          f"{n_invalid} invalid, {len(kb_entries)} convertible to KB entries "
          f"(pharmacist_reviewed: {n_reviewed}, pmda_transcribed: {n_transcribed})")
    if args.kb_out:
        with open(args.kb_out, "w", encoding="utf-8") as f:
            json.dump(kb_entries, f, ensure_ascii=False, indent=1)
        print(f"Wrote {len(kb_entries)} KB entr(ies) to {args.kb_out}")
    return 1 if n_invalid else 0


if __name__ == "__main__":
    sys.exit(main())
