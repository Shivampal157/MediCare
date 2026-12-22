"""FastAPI Entrypoint for MediCare Python AI Agent Service (port 4005)."""

from __future__ import annotations

from typing import Any, Literal

from fastapi import FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field

from app.agent import MediCareClinicalAgent
from app.sql_store import SqlAnalyticsStore, load_latest_eval_report
from app.tools import TOOL_SCHEMAS

app = FastAPI(
    title="MediCare AI Agent & GraphRAG Service",
    version="1.0.0",
    description=(
        "Multi-step clinical triage agent with Hybrid Vector RAG (TF-IDF + SVD), "
        "Clinical Knowledge Graph (GraphRAG), tool-calling trace, SQLite analytics, "
        "and reproducible evaluation benchmarks."
    ),
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

agent = MediCareClinicalAgent()
sql_store = SqlAnalyticsStore()


class ChatMessage(BaseModel):
    role: str = "user"
    text: str | None = None
    content: str | None = None


class ChatRequest(BaseModel):
    messages: list[ChatMessage] = Field(default_factory=list)
    mode: Literal["baseline_keyword", "vector_rag", "graph_rag", "agent_hybrid"] = "agent_hybrid"


class AgentQueryRequest(BaseModel):
    query: str = Field(..., min_length=1, max_length=600)
    mode: Literal["baseline_keyword", "vector_rag", "graph_rag", "agent_hybrid"] = "agent_hybrid"


@app.get("/health")
def health() -> dict[str, Any]:
    return {
        "ok": True,
        "service": "ai-agent-service",
        "port": 4005,
        "rag": agent.rag.corpus_stats(),
        "graph": agent.graph.stats(),
        "tools_registered": len(TOOL_SCHEMAS),
    }


@app.get("/api/ai/tools")
def list_tools() -> dict[str, Any]:
    return {"success": True, "tools": TOOL_SCHEMAS}


@app.post("/api/ai/agent/query")
async def agent_query(req: AgentQueryRequest) -> dict[str, Any]:
    result = agent.run(req.query, mode=req.mode)
    if req.mode == "agent_hybrid":
        result = await agent.maybe_polish_with_gemini(req.query, result)

    sql_store.log_triage(
        mode=result["mode"],
        language=result["language"],
        query=req.query,
        predicted_intent=result["predicted_intent"],
        predicted_target=result["predicted_target"],
        is_emergency=result["is_emergency"],
        safety_refused=result["safety_refused"],
        latency_ms=result["latency_ms"],
        est_cost_usd=result["est_cost_usd"],
        tool_count=len(result["tool_calls"]),
    )
    return {"success": True, **result}


@app.post("/api/ai/chat")
async def chat_compat(req: ChatRequest) -> dict[str, Any]:
    """Drop-in compatible with MediCare's React AiChat.jsx widget."""
    user_msgs = [
        (m.text or m.content or "").strip()
        for m in req.messages
        if m.role != "assistant" and (m.text or m.content or "").strip()
    ]
    if not user_msgs:
        raise HTTPException(status_code=400, detail="Please type a question.")

    last_query = user_msgs[-1][:500]
    result = agent.run(last_query, mode=req.mode)
    if req.mode == "agent_hybrid":
        result = await agent.maybe_polish_with_gemini(last_query, result)

    sql_store.log_triage(
        mode=result["mode"],
        language=result["language"],
        query=last_query,
        predicted_intent=result["predicted_intent"],
        predicted_target=result["predicted_target"],
        is_emergency=result["is_emergency"],
        safety_refused=result["safety_refused"],
        latency_ms=result["latency_ms"],
        est_cost_usd=result["est_cost_usd"],
        tool_count=len(result["tool_calls"]),
    )

    return {
        "success": True,
        "reply": result["reply"],
        "mode": result["mode"],
        "predictedTarget": result["predicted_target"],
        "isEmergency": result["is_emergency"],
        "safetyRefused": result["safety_refused"],
        "citations": result["citations"],
        "graphPaths": result["graph_paths"],
        "toolCalls": result["tool_calls"],
        "latencyMs": result["latency_ms"],
    }


@app.get("/api/ai/graph/explore")
def explore_graph(symptom: str = Query(..., min_length=1, description="Symptom or test keyword")) -> dict[str, Any]:
    return {
        "success": True,
        "query": symptom,
        "graph_stats": agent.graph.stats(),
        "expansion": agent.graph.expand_multi_hop(symptom, max_hops=2),
    }


@app.get("/api/ai/analytics/sql")
def sql_analytics() -> dict[str, Any]:
    return {"success": True, "analytics": sql_store.get_analytics_summary()}


@app.get("/api/ai/eval/latest")
def latest_eval() -> dict[str, Any]:
    report = load_latest_eval_report()
    if report is None:
        raise HTTPException(status_code=404, detail="No eval report found. Run python eval/run_eval.py")
    return {"success": True, "report": report}
