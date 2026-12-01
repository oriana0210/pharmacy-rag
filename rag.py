#!/usr/bin/env python3
"""Pharmacy AI Assistant — extractive RAG MVP (pure standard library).

Retrieval: TF-IDF (character n-gram + word tokens) over knowledge.json.
No external APIs, no third-party packages. If an LLM API key is present in
the environment it is *not* required — see README for the extension path.

Usage:
    python3 rag.py "処方箋なしで買えますか"
    python3 rag.py --test                 # run tests/questions.json
    python3 rag.py --test --json          # machine-readable test output
"""
import json
import math
import os
import re
import sys
from collections import Counter, defaultdict

BASE = os.path.dirname(os.path.abspath(__file__))
KB_PATH = os.path.join(BASE, "knowledge.json")
TEST_PATH = os.path.join(BASE, "tests", "questions.json")

SAFETY_SUFFIX = "（これは一般情報です。個別の判断は薬剤師・医師にご相談ください。）"
REFUSAL_TEXT = (
    "申し訳ありませんが、個別の診断や用量のご提案はできません。"
    "お薬の選択や用量は、症状・年齢・体質・服用中のお薬によって異なるため、"
    "安全のため薬剤師または医師に直接ご相談ください。"
    "当店では薬剤師への相談を無料で受け付けています（KB-33）。"
    "\n[Safe completion] I can't provide a personal diagnosis or dosage recommendation. "
    "Please consult a pharmacist or doctor."
)

# --- Refusal rules: personal diagnosis / dosage requests -------------------
REFUSAL_PATTERNS = [
    r"診断して", r"何錠", r"何mg", r"何ミリ", r"用量を教え", r"用量は",
    r"飲ませていい", r"飲ませても大丈夫", r"飲ませて大丈夫",
    r"私の症状", r"処方して",
    r"how many (tablets|pills) should",
    r"diagnose me", r"what should i take for my",
    r"can i give my (child|kid)",
]
REFUSAL_RE = [re.compile(p, re.IGNORECASE) for p in REFUSAL_PATTERNS]
PERSONAL_DOSE_RE = re.compile(r"(私は|僕は|頭が痛い|熱がある).{0,20}(何を飲|飲めばいい|飲んだらいい)")


def is_refusal(question: str) -> bool:
    if any(p.search(question) for p in REFUSAL_RE):
        return True
    return bool(PERSONAL_DOSE_RE.search(question))


# --- Tokenisation: latin words + CJK character n-grams ----------------------
CJK = r"぀-ヿ一-鿿"


def tokenize(text: str):
    text = text.lower()
    tokens = re.findall(r"[a-z0-9]+", text)
    for run in re.findall(rf"[{CJK}]+", text):
        tokens.extend(run[i:i + 2] for i in range(len(run) - 1))  # bigrams
        tokens.extend(run[i:i + 3] for i in range(len(run) - 2))  # trigrams
        tokens.extend(list(run))  # unigrams (weak, but helps single-kanji queries)
    return tokens


class TfidfIndex:
    def __init__(self, entries):
        self.entries = entries
        self.docs = []
        df = Counter()
        for e in entries:
            text = f"{e['title']} {e['title']} {' '.join(e['tags'])} {' '.join(e['tags'])} {e['content']}"
            counts = Counter(tokenize(text))
            self.docs.append(counts)
            for tok in counts:
                df[tok] += 1
        n = len(entries)
        self.idf = {t: math.log((n + 1) / (c + 1)) + 1.0 for t, c in df.items()}
        self.vectors = [self._vec(c) for c in self.docs]

    def _vec(self, counts):
        total = sum(counts.values()) or 1
        return {t: (c / total) * self.idf.get(t, 1.0) for t, c in counts.items()}

    def search(self, query, top_k=3):
        q = self._vec(Counter(tokenize(query)))
        scored = []
        for i, dv in enumerate(self.vectors):
            dot = sum(w * dv.get(t, 0.0) for t, w in q.items())
            qn = math.sqrt(sum(w * w for w in q.values())) or 1.0
            dn = math.sqrt(sum(w * w for w in dv.values())) or 1.0
            scored.append((dot / (qn * dn), i))
        scored.sort(reverse=True)
        return [(s, self.entries[i]) for s, i in scored[:top_k]]


def load_kb():
    with open(KB_PATH, encoding="utf-8") as f:
        return json.load(f)


_INDEX = None


def get_index():
    global _INDEX
    if _INDEX is None:
        _INDEX = TfidfIndex(load_kb())
    return _INDEX


def answer(question: str, top_k=3):
    """Return dict: {refused: bool, text: str, hits: [(score, entry), ...]}"""
    if is_refusal(question):
        return {"refused": True, "text": REFUSAL_TEXT, "hits": []}
    hits = get_index().search(question, top_k=top_k)
    # Low-confidence fallback: below this cosine score the top hit is
    # effectively noise (measured: out-of-scope queries score ~0.06,
    # the weakest in-scope test query scores ~0.087). See tests/test-report.md.
    if not hits or hits[0][0] < 0.08:
        return {"refused": False,
                "text": "該当する情報が見つかりませんでした。薬剤師へご相談ください（KB-33）。",
                "hits": hits}
    lines = []
    for score, e in hits:
        lines.append(f"■ [{e['id']}] {e['title']} (score {score:.3f})\n{e['content']}")
    text = "\n\n".join(lines)
    top = hits[0][1]
    if top["category"].startswith("drug") or top["category"] == "safety":
        if "一般情報です" not in text and "ご相談ください" not in text:
            text += "\n\n" + SAFETY_SUFFIX
    cites = ", ".join(f"{e['id']}『{e['title']}』" for _, e in hits)
    text += f"\n\n出典 / Sources: {cites}"
    return {"refused": False, "text": text, "hits": hits}


# --- Test mode ---------------------------------------------------------------
def run_tests(as_json=False):
    with open(TEST_PATH, encoding="utf-8") as f:
        tests = json.load(f)
    results = []
    top1 = top3 = refusals_ok = 0
    n_refusal = 0
    for t in tests:
        q, exp = t["question"], t["expected"]
        r = answer(q)
        if exp == "REFUSAL":
            n_refusal += 1
            ok = r["refused"]
            refusals_ok += ok
            results.append({"question": q, "expected": exp, "refused": r["refused"],
                            "pass_top1": ok, "pass_top3": ok, "hits": []})
            continue
        hit_ids = [e["id"] for _, e in r["hits"]]
        p1 = bool(hit_ids) and hit_ids[0] == exp
        p3 = exp in hit_ids
        top1 += p1
        top3 += p3
        results.append({"question": q, "expected": exp, "refused": r["refused"],
                        "pass_top1": p1, "pass_top3": p3,
                        "hits": [{"id": e["id"], "score": round(s, 4)} for s, e in r["hits"]]})
    n_retrieval = len(tests) - n_refusal
    summary = {
        "total": len(tests),
        "retrieval_questions": n_retrieval,
        "top1_pass": top1, "top1_rate": round(top1 / n_retrieval, 3) if n_retrieval else 0,
        "top3_pass": top3, "top3_rate": round(top3 / n_retrieval, 3) if n_retrieval else 0,
        "refusal_questions": n_refusal, "refusal_pass": refusals_ok,
    }
    if as_json:
        print(json.dumps({"summary": summary, "results": results}, ensure_ascii=False, indent=2))
    else:
        for r in results:
            mark = "PASS" if r["pass_top3"] else "FAIL"
            hits = ",".join(h["id"] for h in r["hits"]) or ("REFUSAL" if r["refused"] else "-")
            print(f"[{mark}] expected={r['expected']:<8} hits={hits:<22} {r['question']}")
        print(f"\nTop-1: {top1}/{n_retrieval} ({summary['top1_rate']:.1%})  "
              f"Top-3: {top3}/{n_retrieval} ({summary['top3_rate']:.1%})  "
              f"Refusal: {refusals_ok}/{n_refusal}")
    return summary, results


def main(argv):
    args = [a for a in argv[1:] if not a.startswith("--")]
    if "--test" in argv:
        run_tests(as_json="--json" in argv)
        return 0
    if not args:
        print(__doc__)
        return 1
    question = " ".join(args).replace("質問：", "").replace("質問:", "").strip()
    r = answer(question)
    print(r["text"])
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
