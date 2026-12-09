#!/usr/bin/env python3
"""FastAPI (web API framework) layer for Pharmacy RAG V2 — optional.

Run:  pip install -r requirements-optional.txt && uvicorn api:app --reload
Endpoints:
  GET  /health  liveness + which optional backends are configured
  POST /search  retrieval only: {question, top_k?, mode?} -> hits
  POST /ask     full pipeline:  {question, top_k?, mode?, use_llm?} -> answer
  POST /symptom-search  V4 symptom flow: {symptoms, mode?} -> structured
                        result from symptom.symptom_search (triage first);
                        matched categories include real PMDA products (V5)
  POST /agent-ask       V5 agent layer: {question, planner?} ->
                        {answer, trace, triage, refused, planner} from
                        agent.run_agent (tool calling; triage enforced
                        first; planner is "llm" with a key, otherwise the
                        deterministic fallback router — never hidden)

FastAPI is an optional dependency (same guarded-import pattern as app.py):
running this file without it prints install instructions, no traceback.
The core engine (rag.py) stays pure standard library.
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

try:
    from fastapi import FastAPI
    from pydantic import BaseModel
except ImportError:
    FastAPI = None

if FastAPI is None:
    if __name__ == "__main__":
        print("fastapi is not installed. Install the optional API deps with:")
        print("  pip install -r requirements-optional.txt")
        print("Then run:  uvicorn api:app --reload")
        print("Or use the CLI instead: python3 rag.py \"処方箋なしで買えますか\"")
else:
    import retrieval
    from agent import run_agent
    from llm_answer import answer_with_llm, llm_configured
    from products import load_products
    from rag import answer, get_index, load_kb
    from symptom import symptom_search

    app = FastAPI(title="Pharmacy RAG API", version="5.0")

    class SearchRequest(BaseModel):
        question: str
        top_k: int = 3
        mode: str = "tfidf"

    class AskRequest(SearchRequest):
        use_llm: bool = False

    class SymptomRequest(BaseModel):
        symptoms: str
        mode: str = "tfidf"

    class AgentRequest(BaseModel):
        question: str
        planner: str = "auto"

    def _hits_json(hits):
        return [{"id": e["id"], "title": e["title"], "category": e["category"],
                 "score": round(float(s), 4)} for s, e in hits]

    @app.get("/health")
    def health():
        return {
            "status": "ok",
            "kb_entries": len(load_kb()),
            "pmda_products": len(load_products()),
            "embedding_available": retrieval.embedding_available(load_kb()),
            "llm_configured": llm_configured(),  # bool only — never the key
        }

    @app.post("/search")
    def search(req: SearchRequest):
        entries = load_kb()
        hits, backend = retrieval.search(
            req.question, top_k=req.top_k, mode=req.mode,
            tfidf_index=get_index(), entries=entries)
        return {"question": req.question, "backend": backend,
                "hits": _hits_json(hits)}

    @app.post("/ask")
    def ask(req: AskRequest):
        if req.use_llm:
            r = answer_with_llm(req.question, top_k=req.top_k, mode=req.mode)
        else:
            r = dict(answer(req.question, top_k=req.top_k, mode=req.mode),
                     llm_used=False)
        return {"question": req.question, "refused": r["refused"],
                "text": r["text"], "backend": r.get("backend"),
                "low_confidence": r.get("low_confidence", False),
                "llm_used": r.get("llm_used", False),
                "triage": r.get("triage"),
                "hits": _hits_json(r["hits"])}

    @app.post("/symptom-search")
    def symptom_search_endpoint(req: SymptomRequest):
        # Triage runs first inside symptom_search; EMERGENCY/URGENT
        # results carry matched=[] by construction. Matched categories
        # include the real PMDA products for that category (each with
        # its review-pending label and PMDA source URL).
        return symptom_search(req.symptoms, mode=req.mode)

    @app.post("/agent-ask")
    def agent_ask(req: AgentRequest):
        # Tool-calling agent: triage_check is enforced first inside
        # run_agent; EMERGENCY/URGENT and refused runs return a trace
        # containing no product tool calls.
        return run_agent(req.question, planner=req.planner)
