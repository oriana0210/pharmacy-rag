#!/usr/bin/env python3
"""Symptom search — Pharmacy RAG V4 (new positioning, 2026-12-07).

Product (see docs/product-document.md): a fuzzy symptom-search tool for
FOREIGN users in Japan. The user types symptoms in their own language;
this module matches them to symptom CATEGORIES and returns the category-
level general information already in knowledge.json, plus how-to-obtain
channel labels and a Japanese communication card for the pharmacist.

It returns NO new medical content: every drug-information text in the
result is either a knowledge.json entry, verbatim, or — since V5 — a
real PMDA product record from products.py (transcribed verbatim from
the official PMDA package insert, surfaced per matched category with
its review-pending label, source URL and insert date).

Pipeline order (mandatory, same discipline as rag.answer):
  1. triage.check() FIRST. EMERGENCY/URGENT -> triage only, zero
     categories. CAUTION -> warning carried through with the results.
  2. Category matching reuses rag.TfidfIndex (no duplicated TF-IDF):
     each category is indexed as one pseudo-document built from its
     multilingual symptom phrases (weighted) + its mapped KB entries.
     A verbatim symptom-phrase hit adds a fixed boost.
  3. Categories below the score threshold are dropped; if none remain,
     matched is empty and the caller shows the consult-a-pharmacist
     fallback.

Usage:
    python3 symptom.py "I have a headache and a fever"
    python3 symptom.py "有点咳嗽"
    python3 symptom.py --test            # tests/symptom_cases.json
    python3 symptom.py --test --json
"""
import json
import os
import sys
from collections import Counter

BASE = os.path.dirname(os.path.abspath(__file__))
SYMPTOMS_PATH = os.path.join(BASE, "data", "symptoms.json")
TEST_PATH = os.path.join(BASE, "tests", "symptom_cases.json")

sys.path.insert(0, BASE)

import rag  # noqa: E402  (reuse tokenize/TfidfIndex/load_kb — no duplication)
import triage  # noqa: E402

DISCLAIMER = (
    "Reference only — not medical guidance. This tool matches your words to "
    "categories of general drug information registered in Japan; it does not "
    "diagnose and does not recommend medicine for you. Please confirm with a "
    "pharmacist or doctor. / 参考情報のみ — 医薬品の一般情報を症状カテゴリで"
    "検索するツールです。診断や個別の推奨はしません。薬剤師・医師にご確認ください。"
)

# A verbatim symptom phrase (length >= 2) found in the input adds this
# boost on top of the TF-IDF cosine score. Calibrated against
# tests/symptom_cases.json (see tests/test-report-v4-symptom.md).
PHRASE_BOOST = 0.30
SCORE_THRESHOLD = 0.30
MAX_CATEGORIES = 3
# Per-category product payload cap: since the full PMDA crawl was wired
# in (2026-12-09) a category can hold hundreds of products; the result
# carries the first PRODUCTS_PER_CATEGORY plus the full count in
# ``products_total`` so surfaces stay readable without hiding the total.
PRODUCTS_PER_CATEGORY = 10


def load_symptoms():
    with open(SYMPTOMS_PATH, encoding="utf-8") as f:
        return json.load(f)["categories"]


def _kb_by_id():
    return {e["id"]: e for e in rag.load_kb()}


def _category_docs(categories, kb):
    """Build pseudo-entries so rag.TfidfIndex can index the categories.

    Document text = symptom phrases x3 (the matching surface) + category
    names + the mapped KB entries' titles/tags/content (so free symptom
    descriptions also match through the KB vocabulary).
    """
    docs = []
    for c in categories:
        phrases = [p for lang in ("jp", "en", "zh") for p in c["phrases"].get(lang, [])]
        kb_text = []
        for kid in c["kb_ids"]:
            e = kb.get(kid)
            if e:
                kb_text.append(f"{e['title']} {' '.join(e['tags'])} {e['content']}")
        names = f"{c['name']['jp']} {c['name']['en']} {c['name']['zh']}"
        docs.append({
            "id": c["id"],
            "title": names,
            "tags": phrases,
            "content": (" ".join(phrases) + " ") * 2 + " ".join(kb_text),
        })
    return docs


_INDEX = None
_CATEGORIES = None


def get_symptom_index():
    global _INDEX, _CATEGORIES
    if _INDEX is None:
        _CATEGORIES = load_symptoms()
        _INDEX = rag.TfidfIndex(_category_docs(_CATEGORIES, _kb_by_id()))
    return _INDEX, _CATEGORIES


def _phrase_boost(text, category):
    low = text.lower()
    for lang in ("jp", "en", "zh"):
        for p in category["phrases"].get(lang, []):
            if len(p) >= 2 and p.lower() in low:
                return PHRASE_BOOST
    return 0.0


def _pharmacist_card(category):
    return (f"すみません、{category['card_symptom_jp']}。"
            f"{category['card_category_jp']}の薬はありますか。")


def symptom_search(text, mode="tfidf"):
    """Structured symptom search. ``mode`` is accepted for interface
    consistency with rag.answer(); category matching is TF-IDF based in
    this build (the symptom surface is short phrases, where the measured
    TF-IDF baseline is the gated, verified path).

    Returns {triage, matched: [{category_id, name, score, entries,
    products, how_to_obtain, pharmacist_card_jp}], disclaimer}.
    ``products`` are the real PMDA product records (products.py) mapped
    to the category — official insert fields with the review-pending
    label; empty for categories with no PMDA product ingested yet.
    """
    import products as _products  # local import: keeps symptom.py light
    tri = triage.check(text)
    if triage.is_blocking(tri):
        return {"triage": tri, "matched": [], "disclaimer": DISCLAIMER}
    index, categories = get_symptom_index()
    by_id = {c["id"]: c for c in categories}
    kb = _kb_by_id()
    raw = index.search(text, top_k=len(categories))
    scored = []
    for score, doc in raw:
        cat = by_id[doc["id"]]
        total = score + _phrase_boost(text, cat)
        if total >= SCORE_THRESHOLD:
            scored.append((total, cat))
    scored.sort(key=lambda x: -x[0])
    matched = []
    for total, cat in scored[:MAX_CATEGORIES]:
        entries = []
        for kid in cat["kb_ids"]:
            e = kb.get(kid)
            if e:
                entries.append({"id": e["id"], "title": e["title"],
                                "category": e["category"],
                                "content": e["content"]})
        cat_products = _products.products_for_category(cat["id"])
        matched.append({
            "category_id": cat["id"],
            "name": cat["name"],
            "score": round(float(total), 4),
            "entries": entries,
            "products": cat_products[:PRODUCTS_PER_CATEGORY],
            "products_total": len(cat_products),
            "how_to_obtain": cat["how_to_obtain"],
            "pharmacist_card_jp": _pharmacist_card(cat),
        })
    return {"triage": tri, "matched": matched, "disclaimer": DISCLAIMER}


# --- Test mode ---------------------------------------------------------------
def run_tests(as_json=False):
    with open(TEST_PATH, encoding="utf-8") as f:
        cases = json.load(f)
    results = []
    langs = {}
    passed = 0
    for c in cases:
        r = symptom_search(c["input"])
        exp = c["expected"]
        if exp == "TRIAGE":
            ok = triage.is_blocking(r["triage"]) and not r["matched"]
            got = f"TRIAGE({r['triage']['level']})" if triage.is_blocking(r["triage"]) else \
                ",".join(m["category_id"] for m in r["matched"]) or "NONE"
        elif exp == "NONE":
            ok = not r["matched"]
            got = ",".join(m["category_id"] for m in r["matched"]) or "NONE"
        else:
            ids = [m["category_id"] for m in r["matched"]]
            ok = bool(ids) and ids[0] == exp
            if c.get("expected_in_top3"):
                ok = exp in ids
            got = ",".join(ids) or "NONE"
            if c.get("expected_triage"):
                ok = ok and r["triage"]["level"] == c["expected_triage"]
        passed += ok
        lg = langs.setdefault(c.get("lang", "?"), {"total": 0, "pass": 0})
        lg["total"] += 1
        lg["pass"] += ok
        results.append({"input": c["input"], "lang": c.get("lang"),
                        "expected": exp, "got": got, "pass": bool(ok),
                        "triage": r["triage"]["level"],
                        "scores": [m["score"] for m in r["matched"]]})
    summary = {"total": len(cases), "pass": passed,
               "pass_rate": round(passed / len(cases), 3) if cases else 0,
               "languages": {k: {**v, "pass_rate": round(v["pass"] / v["total"], 3)}
                             for k, v in sorted(langs.items())}}
    if as_json:
        print(json.dumps({"summary": summary, "results": results},
                         ensure_ascii=False, indent=2))
    else:
        for r in results:
            mark = "PASS" if r["pass"] else "FAIL"
            print(f"[{mark}] ({r['lang']}) expected={r['expected']:<12} got={r['got']:<28} {r['input']}")
        print(f"\nSymptom total: {passed}/{len(cases)} ({summary['pass_rate']:.1%})")
        for k, v in summary["languages"].items():
            print(f"  {k}: {v['pass']}/{v['total']} ({v['pass_rate']:.1%})")
    return summary, results


def main(argv):
    if "--test" in argv:
        run_tests(as_json="--json" in argv)
        return 0
    args = [a for a in argv[1:] if not a.startswith("--")]
    if not args:
        print(__doc__)
        return 1
    text = " ".join(args).strip()
    r = symptom_search(text)
    tri = r["triage"]
    if tri["level"] != "NONE":
        print(f"[{tri['level']}] {tri['text']}\n")
    if triage.is_blocking(tri):
        print(r["disclaimer"])
        return 0
    if not r["matched"]:
        print("該当する症状カテゴリが見つかりませんでした。"
              "薬剤師へ直接ご相談ください（KB-33）。\n")
        print(r["disclaimer"])
        return 0
    for m in r["matched"]:
        print(f"■ {m['name']['jp']} / {m['name']['en']} / {m['name']['zh']} "
              f"(score {m['score']:.3f})")
        print(f"  渠道 / Channel: {m['how_to_obtain']['label']['en']} / "
              f"{m['how_to_obtain']['label']['zh']}")
        print(f"  薬剤師への一言 / Pharmacist card: {m['pharmacist_card_jp']}")
        for e in m["entries"]:
            print(f"  - [{e['id']}] {e['title']}\n    {e['content']}")
        for p in m.get("products", []):
            print(f"  ◆ [PMDA] {p['name_jp']} / {p['name_en']} "
                  f"({p['risk_class']}, {p['maker']})")
            if p["review_pending"]:
                print(f"    {p['review_label']}")
            print(f"    効能・効果: {p['indications']}")
            print(f"    用法・用量（添付文書）: {p['label_dosage_text']}")
            print(f"    出典: {p['pmda_source_url']}（改訂: {p['insert_date_display']}）")
        if m.get("products_total", 0) > len(m.get("products", [])):
            print(f"  ◆ PMDA products in this category: "
                  f"{m['products_total']} total, first "
                  f"{len(m['products'])} shown above.")
        print()
    print(r["disclaimer"])
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
