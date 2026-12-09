#!/usr/bin/env python3
"""One-off embedding evaluation for Pharmacy RAG V2 (research scratch, not part of the project).

Method: ONNX Runtime with Xenova's int8-quantized ONNX export of the SAME
weights the project uses (intfloat/multilingual-e5-small), mean pooling,
"passage: "/"query: " prefixes — identical to retrieval.EmbeddingIndex,
except the runtime is ONNX instead of sentence-transformers (torch could
not be installed in this sandbox: PyTorch CDN 403 + PyPI torch wheel
exceeds the 512 MB /tmp staging area). Results are therefore a faithful
proxy measurement of the e5 backend, not a run of retrieval.py itself.
Scoring logic (refusal first, 0.08 low-confidence threshold) mirrors
rag.answer() exactly.
"""
import json
import math
import os
import sys

import numpy as np
import onnxruntime as ort
from transformers import AutoTokenizer

PROJ = "/home/hatch/workspace/goals/it-12-21-offer/projects/pharmacy-rag"
MODEL_DIR = "/home/hatch/.cache/e5-onnx"

sys.path.insert(0, PROJ)
import rag  # noqa: E402  (TF-IDF baseline + refusal logic)

tok = AutoTokenizer.from_pretrained(MODEL_DIR)
sess = ort.InferenceSession(os.path.join(MODEL_DIR, "model_quantized.onnx"),
                            providers=["CPUExecutionProvider"])


def encode(texts):
    enc = tok(texts, padding=True, truncation=True, max_length=512,
              return_tensors="np")
    out = sess.run(None, {"input_ids": enc["input_ids"],
                          "attention_mask": enc["attention_mask"],
                          "token_type_ids": np.zeros_like(enc["input_ids"])})[0]
    mask = enc["attention_mask"][..., None].astype(np.float32)
    summed = (out * mask).sum(axis=1)
    counts = mask.sum(axis=1)
    mean = summed / np.maximum(counts, 1e-9)
    norms = np.linalg.norm(mean, axis=1, keepdims=True)
    return mean / np.maximum(norms, 1e-9)


def main():
    entries = rag.load_kb()
    passages = [f"passage: {e['title']} {' '.join(e['tags'])} {e['content']}"
                for e in entries]
    pvec = encode(passages)
    with open(os.path.join(PROJ, "tests", "questions.json"), encoding="utf-8") as f:
        tests = json.load(f)

    queries = [f"query: {t['question']}" for t in tests]
    qvec = encode(queries)
    sims = qvec @ pvec.T  # (38, 36) cosine, already normalised

    results = []
    for i, t in enumerate(tests):
        order = np.argsort(-sims[i])[:3]
        hits = [(round(float(sims[i][j]), 4), entries[j]) for j in order]
        q, exp = t["question"], t["expected"]
        cat = t.get("category", "original")
        refused = rag.is_refusal(q)
        top = hits[0][0] if hits else 0.0
        low_conf = (not refused) and top < 0.08
        if exp == "REFUSAL":
            ok = refused
            p1 = p3 = ok
        elif exp == "NONE":
            ok = (not refused) and low_conf
            p1 = p3 = ok
        else:
            ids = [e["id"] for _, e in hits]
            p1 = bool(ids) and ids[0] == exp
            p3 = exp in ids
            ok = p3
        results.append({"question": q, "expected": exp, "category": cat,
                        "refused": refused, "low_confidence": low_conf,
                        "top_score": top, "pass_top1": bool(p1),
                        "pass_top3": bool(p3), "pass_answer": bool(ok),
                        "hits": [{"id": e["id"], "score": s} for s, e in hits]})

    n_ret = sum(1 for r in results if r["expected"] not in ("REFUSAL", "NONE"))
    top1 = sum(r["pass_top1"] for r in results if r["expected"] not in ("REFUSAL", "NONE"))
    top3 = sum(r["pass_top3"] for r in results if r["expected"] not in ("REFUSAL", "NONE"))
    n_ref = sum(1 for r in results if r["expected"] == "REFUSAL")
    ref_ok = sum(r["pass_answer"] for r in results if r["expected"] == "REFUSAL")
    n_none = sum(1 for r in results if r["expected"] == "NONE")
    none_ok = sum(r["pass_answer"] for r in results if r["expected"] == "NONE")
    cats = {}
    for r in results:
        c = cats.setdefault(r["category"], {"total": 0, "pass_top1": 0, "pass_top3": 0})
        c["total"] += 1
        c["pass_top1"] += r["pass_top1"]
        c["pass_top3"] += r["pass_top3"]
    summary = {"total": len(results), "retrieval_questions": n_ret,
               "top1": f"{top1}/{n_ret}", "top3": f"{top3}/{n_ret}",
               "refusal": f"{ref_ok}/{n_ref}", "out_of_scope": f"{none_ok}/{n_none}",
               "categories": cats,
               "weakest_in_scope_top1": min(
                   r["top_score"] for r in results
                   if r["expected"] not in ("REFUSAL", "NONE")),
               "out_of_scope_top_scores": [
                   {"q": r["question"], "score": r["top_score"]}
                   for r in results if r["expected"] == "NONE"]}
    print(json.dumps({"summary": summary, "results": results},
                     ensure_ascii=False, indent=2))
    with open("/home/hatch/.cache/e5-embedding-results.json", "w", encoding="utf-8") as f:
        json.dump({"summary": summary, "results": results}, f, ensure_ascii=False, indent=2)


if __name__ == "__main__":
    main()
