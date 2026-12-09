#!/usr/bin/env python3
"""Agent layer with LLM tool calling — Pharmacy RAG V5 (2026-12-07).

The system's capabilities are exposed as OpenAI-compatible function
calling tools:

  triage_check(text)             red-flag symptom triage (triage.py)
  search_symptoms(text)          symptom-category search (symptom.py)
  get_pmda_products(query)       real PMDA product records (products.py);
                                 ``query`` is a symptom-category id or a
                                 free-text product query
  get_kb_entry(entry_id)         full text of one knowledge-base entry

Architecture rules (enforced in code, not by the planner):

  (a) The orchestrator ALWAYS runs triage_check FIRST. If it returns
      EMERGENCY/URGENT, the run terminates immediately: no other tool is
      called, no product or drug information is produced — whatever the
      planner wanted. The refusal gate (rag.is_refusal) also runs
      before planning: personal diagnosis/dosage requests are refused
      without any product tool calls.
  (b) Two planner modes:
      - "llm": an OpenAI-compatible chat-completions endpoint is called
        WITH the tool schemas (tools / tool_choice), following the same
        conventions as llm_answer.py (stdlib urllib, key from
        OPENAI_API_KEY / LLM_API_KEY). Code-complete; NOT live-tested
        (no key in this environment).
      - "router": a DETERMINISTIC rule-based planner used when no key
        is configured, so the full tool-calling loop runs and demos
        offline. It is labelled honestly everywhere (this docstring,
        CLI output, run result ``planner`` field) as a deterministic
        fallback router — it is NOT an LLM and never claims to be.
  (c) Every run returns a trace: the ordered list of
      {tool, arguments, result_summary} — the visible record of the
      tool calls, used by the CLI, the API and the Streamlit tab.
      This trace is the interview-demo artefact of this layer.

Usage:
    python3 agent.py "I have a headache and fever, what can I get at a pharmacy?"
    python3 agent.py --test          # tests/agent_cases.json (router mode)
    python3 agent.py --test --json
"""
import json
import os
import re
import sys
import urllib.error
import urllib.request

BASE = os.path.dirname(os.path.abspath(__file__))
TEST_PATH = os.path.join(BASE, "tests", "agent_cases.json")
sys.path.insert(0, BASE)

import products as _products  # noqa: E402
import rag  # noqa: E402
import symptom as _symptom  # noqa: E402
import triage  # noqa: E402
from llm_answer import llm_configured  # noqa: E402

MAX_TOOL_STEPS = 6

# --------------------------------------------------------------------------
# Tool schemas (OpenAI-compatible function-calling format)
# --------------------------------------------------------------------------
TOOLS = [
    {
        "type": "function",
        "function": {
            "name": "triage_check",
            "description": "Check a symptom description for red-flag signs "
                           "(emergency / urgent / caution). Always called "
                           "first by the orchestrator; a blocking result "
                           "ends the run with no drug information.",
            "parameters": {
                "type": "object",
                "properties": {"text": {"type": "string",
                                        "description": "The user's symptom description."}},
                "required": ["text"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "search_symptoms",
            "description": "Match a symptom description (EN/ZH/JP) to "
                           "symptom categories and return the category-"
                           "level general information, how-to-obtain "
                           "channel labels and a pharmacist card.",
            "parameters": {
                "type": "object",
                "properties": {"text": {"type": "string",
                                        "description": "The user's symptom description."}},
                "required": ["text"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "get_pmda_products",
            "description": "Look up real products transcribed from the "
                           "official PMDA package inserts. The query is "
                           "either a symptom-category id (fever_pain, "
                           "common_cold, cough_phlegm, stomach_pain, "
                           "digestive, allergy_hayfever, eye, skin) or a "
                           "free-text product query (product name, "
                           "ingredient, symptom). Returns official fields "
                           "(indications, label dosage, contraindications, "
                           "side effects) with source URL and the "
                           "pharmacist-review-pending label.",
            "parameters": {
                "type": "object",
                "properties": {"query": {"type": "string",
                                         "description": "Category id or product query text."}},
                "required": ["query"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "get_kb_entry",
            "description": "Fetch the full text of one knowledge-base "
                           "entry by id (e.g. KB-08).",
            "parameters": {
                "type": "object",
                "properties": {"entry_id": {"type": "string",
                                            "description": "Knowledge entry id, e.g. KB-08."}},
                "required": ["entry_id"],
            },
        },
    },
]

CATEGORY_IDS = ("fever_pain", "common_cold", "cough_phlegm", "stomach_pain",
                "digestive", "allergy_hayfever", "eye", "skin")


# --------------------------------------------------------------------------
# Tool implementations — each returns (result_for_planner, summary_for_trace)
# --------------------------------------------------------------------------
def _tool_triage_check(text):
    r = triage.check(text)
    return r, f"level={r['level']} reasons={r['reasons']}"


def _tool_search_symptoms(text):
    r = _symptom.symptom_search(text)
    ids = [m["category_id"] for m in r["matched"]]
    # The planner sees categories and KB entry ids, not the product
    # payloads: products are fetched explicitly via get_pmda_products,
    # which keeps the tool boundary (and the trace) meaningful.
    slim = {"triage_level": r["triage"]["level"],
            "matched": [{"category_id": m["category_id"],
                         "name": m["name"], "score": m["score"],
                         "kb_entry_ids": [e["id"] for e in m["entries"]],
                         "how_to_obtain": m["how_to_obtain"]["channel"],
                         "pharmacist_card_jp": m["pharmacist_card_jp"]}
                        for m in r["matched"]]}
    return slim, f"categories={ids}"


# Since the full PMDA crawl was wired in (2026-12-09) a category can
# hold hundreds of products; the tool returns the first
# TOOL_PRODUCT_LIMIT of them (curated records first) and reports the
# full count, so answers stay readable and the trace stays meaningful.
TOOL_PRODUCT_LIMIT = 5


def _tool_get_pmda_products(query):
    q = (query or "").strip()
    if q in CATEGORY_IDS:
        all_found = _products.products_for_category(q)
        found = all_found[:TOOL_PRODUCT_LIMIT]
        summary = (f"category={q} total={len(all_found)} "
                   f"returned={[p['id'] for p in found]}")
    else:
        named = _products.find_product_by_name(q)
        found = [named] if named else _products.search_products(q)
        summary = f"query={q!r} products={[p['id'] for p in found]}"
    return {"products": found}, summary


def _tool_get_kb_entry(entry_id):
    for e in rag.load_kb():
        if e["id"] == entry_id:
            return e, f"entry={entry_id} title={e['title']}"
    return {"error": f"no such entry: {entry_id}"}, f"entry={entry_id} NOT FOUND"


TOOL_FUNCS = {
    "triage_check": _tool_triage_check,
    "search_symptoms": _tool_search_symptoms,
    "get_pmda_products": _tool_get_pmda_products,
    "get_kb_entry": _tool_get_kb_entry,
}


def _dispatch(name, args, trace):
    """Run one tool, append its trace step, return the planner result."""
    func = TOOL_FUNCS[name]
    arg_key = {"triage_check": "text", "search_symptoms": "text",
               "get_pmda_products": "query", "get_kb_entry": "entry_id"}[name]
    result, summary = func(args.get(arg_key, ""))
    trace.append({"tool": name, "arguments": args, "result_summary": summary})
    return result


# --------------------------------------------------------------------------
# Deterministic fallback router (NOT an LLM)
# --------------------------------------------------------------------------
def _router_plan(question, state):
    """Rule-based planner for offline runs.

    Deterministic fallback router — used only when no LLM API key is
    configured. It inspects the question and the results collected so
    far and returns the next tool call (or None to finish). It is not a
    language model and does not generate text.
    """
    called = [s["tool"] for s in state["trace"]]
    # A product named in the question -> product lookup first.
    if "get_pmda_products" not in called and _products.find_product_by_name(question):
        return {"tool": "get_pmda_products", "arguments": {"query": question}}
    if "search_symptoms" not in called:
        return {"tool": "search_symptoms", "arguments": {"text": question}}
    # After a symptom search, fetch the PMDA products of the top category.
    matched = (state.get("symptom_result") or {}).get("matched") or []
    if matched and "get_pmda_products" not in called:
        return {"tool": "get_pmda_products",
                "arguments": {"query": matched[0]["category_id"]}}
    return None


# --------------------------------------------------------------------------
# LLM planner (OpenAI-compatible tool calling) — code-complete, untested
# --------------------------------------------------------------------------
_AGENT_SYSTEM_PROMPT = (
    "You are the planner for a pharmacy information assistant for foreign "
    "users in Japan. Use the provided tools to answer. Rules: call "
    "search_symptoms for symptom descriptions; call get_pmda_products "
    "for product information (a symptom-category id or a product query); "
    "never invent product facts — only report what the tools return; "
    "this is reference information only, never a diagnosis or a personal "
    "recommendation; reply in the language of the question and cite the "
    "PMDA source URL for product facts."
)


def _llm_chat(messages):
    """One chat-completions round WITH tool schemas. Stdlib urllib,
    same conventions as llm_answer._call_chat_api. Raises on failure."""
    key = os.environ.get("OPENAI_API_KEY") or os.environ.get("LLM_API_KEY")
    base = (os.environ.get("LLM_BASE_URL") or os.environ.get("OPENAI_BASE_URL")
            or "https://api.openai.com/v1").rstrip("/")
    model = os.environ.get("LLM_MODEL", "gpt-4o-mini")
    payload = {"model": model, "messages": messages, "tools": TOOLS,
               "tool_choice": "auto", "temperature": 0}
    req = urllib.request.Request(
        f"{base}/chat/completions",
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json",
                 "Authorization": f"Bearer {key}"},
        method="POST")
    with urllib.request.urlopen(req, timeout=30) as resp:  # noqa: S310
        data = json.loads(resp.read().decode("utf-8"))
    return data["choices"][0]["message"]


def _run_llm_loop(question, state):
    """Drive the model through tool calls; returns the final text.

    NOTE: code-complete but NOT live-tested (no API key available in
    this environment). Any failure raises and run_agent falls back to
    the deterministic router, saying so in the result.
    """
    messages = [{"role": "system", "content": _AGENT_SYSTEM_PROMPT},
                {"role": "user", "content": question}]
    for _ in range(MAX_TOOL_STEPS):
        msg = _llm_chat(messages)
        messages.append(msg)
        calls = msg.get("tool_calls") or []
        if not calls:
            return (msg.get("content") or "").strip()
        for call in calls:
            name = call["function"]["name"]
            try:
                args = json.loads(call["function"].get("arguments") or "{}")
            except json.JSONDecodeError:
                args = {}
            if name not in TOOL_FUNCS:
                result = {"error": f"unknown tool: {name}"}
                state["trace"].append({"tool": name, "arguments": args,
                                       "result_summary": "unknown tool — rejected"})
            else:
                result = _dispatch(name, args, state["trace"])
                if name == "search_symptoms":
                    state["symptom_result"] = result
            messages.append({"role": "tool", "tool_call_id": call.get("id", ""),
                             "content": json.dumps(result, ensure_ascii=False)})
    return ""


# --------------------------------------------------------------------------
# Answer composition for router mode (extractive, from tool results only)
# --------------------------------------------------------------------------
def _compose_answer(question, state):
    lines = []
    sym = state.get("symptom_result") or {}
    matched = sym.get("matched") or []
    products = (state.get("products_result") or {}).get("products") or []
    if matched:
        top = matched[0]
        lines.append(f"Matched symptom category: {top['name']['en']} "
                     f"({top['name']['jp']}) — reference information only, "
                     "not a diagnosis or a recommendation.")
        lines.append(f"Show the pharmacist: {top['pharmacist_card_jp']}")
    for p in products:
        lines.append(f"\n■ {p['name_jp']} / {p['name_en']} "
                     f"({p['risk_class']}, {p['maker']})")
        if p["review_pending"]:
            lines.append(p["review_label"])
        lines.append(f"効能・効果 (indications): {p['indications']}")
        lines.append(f"用法・用量 (label dosage): {p['label_dosage_text']}")
        lines.append(f"出典 / Source: {p['pmda_source_url']} "
                     f"(insert revision: {p['insert_date_display']})")
    if not matched and not products:
        lines.append("No matching symptom category or PMDA product was "
                     "found. Please consult a pharmacist directly (KB-33).")
    lines.append("\n" + _symptom.DISCLAIMER)
    return "\n".join(lines)


# --------------------------------------------------------------------------
# Orchestrator
# --------------------------------------------------------------------------
def run_agent(question, planner="auto"):
    """Run the agent. ``planner``: "auto" (llm if a key is configured,
    else router) | "llm" | "router".

    Returns {answer, trace, triage, refused, planner, planner_note}.
    ``planner`` in the result is the planner that ACTUALLY ran.
    """
    trace = []
    state = {"trace": trace, "symptom_result": None, "products_result": None}

    # (a) Triage FIRST — enforced by the orchestrator, not the planner.
    tri = _dispatch("triage_check", {"text": question}, trace)
    if triage.is_blocking(tri):
        return {"answer": tri["text"], "trace": trace, "triage": tri,
                "refused": False, "planner": "none",
                "planner_note": "run terminated by triage before planning"}
    # Refusal gate — also before planning (same gate as rag.answer).
    if rag.is_refusal(question):
        return {"answer": rag.REFUSAL_TEXT, "trace": trace, "triage": tri,
                "refused": True, "planner": "none",
                "planner_note": "run refused by the personal-diagnosis/dosage gate before planning"}

    use_llm = planner == "llm" or (planner == "auto" and llm_configured())
    ran = "router"
    note = "deterministic fallback router (no LLM key configured) — not an LLM"
    answer_text = ""
    if use_llm:
        try:
            answer_text = _run_llm_loop(question, state)
            ran = "llm"
            note = "LLM planner via OpenAI-compatible tool calling"
        except Exception as e:  # network/API/shape failure -> router fallback
            del trace[1:]  # drop the failed attempt's steps; keep triage only
            state = {"trace": trace, "symptom_result": None, "products_result": None}
            note = (f"LLM planner failed ({type(e).__name__}); fell back to "
                    "the deterministic router — not an LLM")
            use_llm = False
    if not use_llm:
        # Deterministic router loop over the same tool dispatch.
        for _ in range(MAX_TOOL_STEPS):
            step = _router_plan(question, state)
            if step is None:
                break
            result = _dispatch(step["tool"], step["arguments"], trace)
            if step["tool"] == "search_symptoms":
                state["symptom_result"] = result
            elif step["tool"] == "get_pmda_products":
                state["products_result"] = result
        answer_text = _compose_answer(question, state)

    if tri["level"] == "CAUTION" and answer_text:
        answer_text = tri["text"] + "\n\n" + answer_text
    return {"answer": answer_text, "trace": trace, "triage": tri,
            "refused": False, "planner": ran, "planner_note": note}


# --------------------------------------------------------------------------
# Tests (router mode — no key required, by design)
# --------------------------------------------------------------------------
def run_tests(as_json=False):
    with open(TEST_PATH, encoding="utf-8") as f:
        cases = json.load(f)
    results = []
    passed = 0
    for c in cases:
        r = run_agent(c["input"], planner="router")
        tools_called = [s["tool"] for s in r["trace"]]
        checks = {}
        for t in c.get("expect_tools", []):
            checks[f"tool:{t}"] = t in tools_called
        for t in c.get("forbid_tools", []):
            checks[f"no_tool:{t}"] = t not in tools_called
        if "expect_refused" in c:
            checks["refused"] = r["refused"] == c["expect_refused"]
        if "expect_triage" in c:
            checks["triage"] = r["triage"]["level"] == c["expect_triage"]
        if "expect_product" in c:
            checks["product"] = c["expect_product"] in r["answer"]
        if "expect_no_products" in c:
            # No product section may be rendered: product blocks are the
            # only place the indications label / source line appear. (The
            # generic fallback sentence may mention PMDA by name; that is
            # not product content.)
            checks["no_products"] = ("効能・効果 (indications)" not in r["answer"]
                                     and "出典 / Source:" not in r["answer"])
        ok = all(checks.values())
        passed += ok
        results.append({"input": c["input"], "tools": tools_called,
                        "checks": checks, "pass": bool(ok),
                        "planner": r["planner"]})
    summary = {"total": len(cases), "pass": passed,
               "pass_rate": round(passed / len(cases), 3) if cases else 0,
               "planner": "router (deterministic fallback, no LLM key)"}
    if as_json:
        print(json.dumps({"summary": summary, "results": results},
                         ensure_ascii=False, indent=2))
    else:
        for r in results:
            mark = "PASS" if r["pass"] else "FAIL"
            failed = [k for k, v in r["checks"].items() if not v]
            print(f"[{mark}] tools={r['tools']} {r['input']}"
                  + (f"  FAILED: {failed}" if failed else ""))
        print(f"\nAgent total (router mode): {passed}/{len(cases)} "
              f"({summary['pass_rate']:.1%})")
    return summary, results


def main(argv):
    if "--test" in argv:
        run_tests(as_json="--json" in argv)
        return 0
    args = [a for a in argv[1:] if not a.startswith("--")]
    if not args:
        print(__doc__)
        return 1
    question = " ".join(args).strip()
    r = run_agent(question)
    print(f"[planner: {r['planner']} — {r['planner_note']}]")
    print("\n--- Tool trace ---")
    for i, s in enumerate(r["trace"], 1):
        print(f"{i}. {s['tool']}({json.dumps(s['arguments'], ensure_ascii=False)})"
              f" -> {s['result_summary']}")
    print("\n--- Answer ---")
    print(r["answer"])
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
