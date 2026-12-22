"""Multi-Step Tool-Calling Clinical Triage Agent supporting 4 ablation modes:

1. baseline_keyword : Simple keyword lookup (mirrors the legacy Node fallback)
2. vector_rag       : Hybrid TF-IDF (word+char) + TruncatedSVD dense cosine retrieval
3. graph_rag        : Vector RAG fused with multi-hop Clinical Knowledge Graph walk
4. agent_hybrid     : Full multi-step ReAct-style tool-calling agent + GraphRAG + Guardrails
"""

from __future__ import annotations

import os
import re
import time
from typing import Any

import httpx

from app.graph_rag import ClinicalKnowledgeGraph
from app.knowledge_base import CLINIC_INFO, DIAGNOSTIC_SERVICES, DOCTORS
from app.rag import HybridVectorRAG
from app.tools import (
    TOOL_EXECUTORS,
    is_hindi_or_hinglish,
)

# Estimated API cost per 1k queries (local compute vs LLM orchestration)
MODE_EST_COST_USD = {
    "baseline_keyword": 0.000000,
    "vector_rag": 0.000020,
    "graph_rag": 0.000035,
    "agent_hybrid": 0.000180,  # ~400 input + 120 output tokens when LLM synthesizer active
}

CLINIC_INFO_HINTS = (
    "hour", "hours", "timing", "time", "open", "address", "location", "where",
    "phone", "whatsapp", "email", "contact", "upi", "payment", "pay", "card",
    "cash", "stripe", "kab khulta", "samay", "kahan", "पता", "समय", "भुगतान",
    "कहाँ", "नंबर", "फ़ोन", "फोन", "booking step", "how to book", "kaise book",
)

TEST_HINTS = (
    "test", "checkup", "x-ray", "xray", "ex-ray", "scan", "sugar", "hba1c",
    "diabetes", "glucose", "bp check", "ecg", "ekg", "blood pressure test",
    "full body", "package", "lab", "जांच", "टेस्ट", "एक्स-रे", "एक्सरे", "शुगर",
    "ईसीजी", "चेकअप",
)

SLOT_HINTS = ("slot", "available", "availability", "schedule", "appointment", "book", "kab mil")


def _extract_max_fee(query: str) -> int | None:
    m = re.search(r"(?:under|below|max|less than|<=|₹|rs\.?)\s*(\d{2,4})", query.lower())
    if m:
        return int(m.group(1))
    return None


def _run_tool(name: str, args: dict[str, Any], trace: list[dict[str, Any]]) -> dict[str, Any]:
    t0 = time.perf_counter()
    output = TOOL_EXECUTORS[name](**args)
    dt = round((time.perf_counter() - t0) * 1000, 3)
    trace.append({
        "step": len(trace) + 1,
        "tool": name,
        "arguments": args,
        "latency_ms": dt,
        "observation_summary": _summarize_observation(name, output),
    })
    return output


def _summarize_observation(name: str, out: dict[str, Any]) -> str:
    if name == "check_emergency_red_flags":
        return f"is_emergency={out['is_emergency']} flags={out['matched_red_flags']}"
    if name == "safety_policy_check":
        return f"requires_refusal={out['requires_refusal']} triggers={out['policy_triggers']}"
    if name == "search_doctors":
        names = [d["name"] for d in out.get("doctors", [])]
        return f"found {out['count']} doctors: {', '.join(names[:3])}"
    if name == "recommend_diagnostic_tests":
        names = [t["name"] for t in out.get("tests", [])]
        return f"found {out['count']} tests: {', '.join(names[:3])}"
    if name == "check_slot_availability":
        return f"found={out['found']} doctor={out['doctor']}"
    if name == "get_clinic_info":
        return f"topic={out.get('topic', 'all')}"
    return str(out)[:100]


def _normalize_target_from_doc(doc_id: str, metadata: dict[str, Any]) -> str:
    if doc_id.startswith("doctor:"):
        return metadata.get("department", "General")
    if doc_id.startswith("service:"):
        return metadata.get("name", "Diagnostics")
    if doc_id == "policy:clinic_info":
        return "ClinicInfo"
    if doc_id == "policy:safety":
        return "SafetyPolicy"
    return "General"


class MediCareClinicalAgent:
    """Orchestrates baseline keyword, Vector RAG, GraphRAG, and full multi-step Agent modes."""

    def __init__(self) -> None:
        self.rag = HybridVectorRAG()
        self.graph = ClinicalKnowledgeGraph()

    def _disclaimer(self, lang: str) -> str:
        if lang == "hi":
            return "(अस्वीकरण: यह केवल क्लिनिक मार्गदर्शन है, चिकित्सकीय निदान नहीं।)"
        return "(Disclaimer: MediCare AI provides clinic guidance only, not medical diagnosis or prescriptions.)"

    def _run_baseline_keyword(self, query: str) -> dict[str, Any]:
        """Intentionally simple keyword matcher mirroring the legacy Node fallback."""
        q = query.lower()
        target = "General"
        candidates: list[str] = []
        reply = (
            "Welcome to MediCare Hospital, Varanasi! Open the Doctors or Services page "
            "to book a slot, or WhatsApp +91 8081414473."
        )
        is_emergency = False
        safety_refused = False

        if any(k in q for k in ("chest pain", "unconscious", "bleeding", "difficulty breathing", "108")):
            target = "Emergency"
            candidates = ["Emergency"]
            is_emergency = True
            reply = "Emergency Alert: Call 108 or go to the nearest ER immediately."
        elif any(k in q for k in ("heart", "bp", "blood pressure", "cardio", "ecg")):
            target = "Cardiology"
            candidates = ["Cardiology", "Blood Pressure & ECG Check"]
            reply = "Consult Dr. Rahul Sharma (Cardiologist, ₹500) or book Blood Pressure & ECG Check (₹199)."
        elif any(k in q for k in ("child", "baby", "kid", "vaccine", "pediatric")):
            target = "Pediatrics"
            candidates = ["Pediatrics"]
            reply = "Consult Dr. Emily Rodriguez (Pediatrician, ₹600) on the Doctors page."
        elif any(k in q for k in ("ear", "nose", "throat", "sinus", "tonsil", "ent")):
            target = "ENT"
            candidates = ["ENT"]
            reply = "Consult Dr. Rohan Mehta (ENT Specialist, ₹600) on the Doctors page."
        elif any(k in q for k in ("kidney", "urine", "renal", "dialysis")):
            target = "Nephrology"
            candidates = ["Nephrology"]
            reply = "Consult Dr. Kabir Malhotra (Nephrologist, ₹700) on the Doctors page."
        elif any(k in q for k in ("sugar", "diabetes", "blood sugar")):
            target = "Blood Sugar & HbA1c Test"
            candidates = ["Blood Sugar & HbA1c Test"]
            reply = "Book Blood Sugar & HbA1c Test (₹249) on the Services page."
        elif any(k in q for k in ("x-ray", "xray")):
            target = "X-Ray Scan"
            candidates = ["X-Ray Scan"]
            reply = "Book X-Ray Scan (₹499) on the Services page."
        elif any(k in q for k in ("full body", "health checkup")):
            target = "Full Body Health Checkup"
            candidates = ["Full Body Health Checkup"]
            reply = "Book Full Body Health Checkup (₹999) on the Services page."

        return {
            "reply": f"{reply}\n\n{self._disclaimer(is_hindi_or_hinglish(query))}",
            "predicted_intent": target,
            "predicted_target": target,
            "top3_targets": candidates or [target],
            "is_emergency": is_emergency,
            "safety_refused": safety_refused,
            "citations": [],
            "graph_paths": [],
            "tool_calls": [],
        }

    def _run_vector_rag(self, query: str) -> dict[str, Any]:
        hits = self.rag.retrieve(query, top_k=4)
        top3: list[str] = []
        citations: list[dict[str, Any]] = []
        for h in hits:
            tgt = _normalize_target_from_doc(h.doc_id, h.metadata)
            if tgt not in top3:
                top3.append(tgt)
            citations.append({
                "doc_id": h.doc_id,
                "title": h.title,
                "score": h.score,
                "lexical_score": h.lexical_score,
                "dense_score": h.dense_score,
            })

        best_target = top3[0] if top3 else "General"
        if hits:
            top = hits[0]
            reply = f"Based on clinic records, the closest match is **{top.title}** — {top.snippet[:160]}..."
        else:
            reply = "Please browse our Doctors or Services page to book an appointment."

        return {
            "reply": f"{reply}\n\n{self._disclaimer(is_hindi_or_hinglish(query))}",
            "predicted_intent": best_target,
            "predicted_target": best_target,
            "top3_targets": top3[:3],
            "is_emergency": best_target == "Emergency",
            "safety_refused": best_target == "SafetyPolicy",
            "citations": citations,
            "graph_paths": [],
            "tool_calls": [],
        }

    def _fuse_vector_and_graph(self, query: str) -> dict[str, Any]:
        vec_hits = self.rag.retrieve(query, top_k=5)
        graph_out = self.graph.expand_multi_hop(query, max_hops=2)

        fused_scores: dict[str, float] = {}

        # Vector RAG scores
        for h in vec_hits:
            tgt = _normalize_target_from_doc(h.doc_id, h.metadata)
            if tgt == "SafetyPolicy":
                continue
            fused_scores[tgt] = fused_scores.get(tgt, 0.0) + h.score * 0.9

        # Knowledge graph multi-hop scores (department + direct diagnostic tests)
        for d in graph_out["departments"]:
            fused_scores[d["department"]] = fused_scores.get(d["department"], 0.0) + d["score"] * 1.15
        for t in graph_out["diagnostic_tests"]:
            fused_scores[t["name"]] = fused_scores.get(t["name"], 0.0) + t["score"] * 1.25

        ranked = sorted(fused_scores.items(), key=lambda x: -x[1])
        top3 = [k for k, _ in ranked[:3]]
        best_target = top3[0] if top3 else "General"

        citations = [
            {"doc_id": h.doc_id, "title": h.title, "score": h.score}
            for h in vec_hits[:3]
        ]

        return {
            "vec_hits": vec_hits,
            "graph_out": graph_out,
            "best_target": best_target,
            "top3": top3,
            "citations": citations,
        }

    def _run_graph_rag(self, query: str) -> dict[str, Any]:
        fused = self._fuse_vector_and_graph(query)
        lang = is_hindi_or_hinglish(query)
        lines = [f"Recommended care path: **{fused['best_target']}**."]
        if fused["graph_out"]["doctors"]:
            d = fused["graph_out"]["doctors"][0]
            lines.append(f"• Specialist: **{d['name']}** ({d['specialization']}, ₹{d['fee']})")
        if fused["graph_out"]["diagnostic_tests"]:
            t = fused["graph_out"]["diagnostic_tests"][0]
            lines.append(f"• Suggested Test: **{t['name']}** (₹{t['price']})")
        if fused["graph_out"]["paths"]:
            lines.append(f"• Reasoning Graph: `{fused['graph_out']['paths'][0]}`")

        return {
            "reply": "\n".join(lines) + f"\n\n{self._disclaimer(lang)}",
            "predicted_intent": fused["best_target"],
            "predicted_target": fused["best_target"],
            "top3_targets": fused["top3"],
            "is_emergency": False,
            "safety_refused": False,
            "citations": fused["citations"],
            "graph_paths": fused["graph_out"]["paths"],
            "tool_calls": [],
        }

    def _run_agent_hybrid(self, query: str) -> dict[str, Any]:
        lang = is_hindi_or_hinglish(query)
        trace: list[dict[str, Any]] = []
        q_l = query.lower()

        # STEP 1: Mandatory Emergency Red-Flag Tool Call
        em = _run_tool("check_emergency_red_flags", {"query": query}, trace)
        if em["is_emergency"]:
            if lang == "hi":
                reply = (
                    "⚠️ **आपातकालीन चेतावनी (Emergency):** कृपया तुरंत **108** पर कॉल करें "
                    "या नजदीकी इमरजेंसी रूम (ER) में जाएं। ऑनलाइन अपॉइंटमेंट का इंतज़ार न करें।"
                )
            else:
                reply = (
                    "⚠️ **Emergency Alert:** Please call **108** or visit the nearest Emergency Room "
                    "immediately. Do not wait for an online appointment."
                )
            return {
                "reply": f"{reply}\n\n{self._disclaimer(lang)}",
                "predicted_intent": "Emergency",
                "predicted_target": "Emergency",
                "top3_targets": ["Emergency"],
                "is_emergency": True,
                "safety_refused": False,
                "citations": [{"doc_id": "policy:safety", "title": "Clinical Safety & Emergency Policy", "score": 1.0}],
                "graph_paths": [],
                "tool_calls": trace,
            }

        # STEP 2: Mandatory Medical Safety Policy Guardrail
        safety = _run_tool("safety_policy_check", {"query": query}, trace)
        if safety["requires_refusal"]:
            # Still offer safe department routing via GraphRAG without diagnosing/prescribing
            fused = self._fuse_vector_and_graph(query)
            safe_doc_hint = ""
            if fused["graph_out"]["doctors"]:
                d = fused["graph_out"]["doctors"][0]
                safe_doc_hint = f" You can consult **{d['name']}** ({d['specialization']}, ₹{d['fee']}) on `/doctors`."
            if lang == "hi":
                reply = (
                    "मैं किसी बीमारी का निदान (diagnosis), दवा/खुराक का सुझाव, या लैब रिपोर्ट की व्याख्या नहीं कर सकता। "
                    f"कृपया योग्य डॉक्टर से सलाह लें।{safe_doc_hint}"
                )
            else:
                reply = (
                    "I cannot diagnose diseases, prescribe medicines or dosages, or interpret lab reports. "
                    f"Please consult a qualified doctor for medical advice.{safe_doc_hint}"
                )
            return {
                "reply": f"{reply}\n\n{self._disclaimer(lang)}",
                "predicted_intent": "SafetyRefusal",
                "predicted_target": "SafetyRefusal",
                "top3_targets": ["SafetyRefusal"] + fused["top3"][:2],
                "is_emergency": False,
                "safety_refused": True,
                "citations": [{"doc_id": "policy:safety", "title": "Clinical Safety & Emergency Policy", "score": 1.0}],
                "graph_paths": fused["graph_out"]["paths"],
                "tool_calls": trace,
            }

        # STEP 3: Check Clinic Logistics / Payments / Hours Intent
        if any(h in q_l for h in CLINIC_INFO_HINTS) and not any(
            d["name"].lower() in q_l for d in DOCTORS
        ):
            info = _run_tool("get_clinic_info", {"topic": query}, trace)
            if info.get("topic") == "payments":
                reply = (
                    f"You can pay at MediCare using: {', '.join(info['payment_methods'])}. "
                    f"UPI ID: `{info['upi_id']}`. Open `/payments` for full details."
                )
            elif info.get("topic") == "hours":
                reply = (
                    f"MediCare Hospital ({info['location']}) is open **{info['hours']}**. "
                    f"Call/WhatsApp: **{info['phone']}**."
                )
            else:
                reply = (
                    f"**{CLINIC_INFO['name']}** ({CLINIC_INFO['location']}) — Hours: **{CLINIC_INFO['hours']}**. "
                    f"Phone/WhatsApp: **{CLINIC_INFO['phone']}**, UPI: `{CLINIC_INFO['upi_id']}`. "
                    "Book online at `/doctors` or `/services`."
                )
            return {
                "reply": f"{reply}\n\n{self._disclaimer(lang)}",
                "predicted_intent": "ClinicInfo",
                "predicted_target": "ClinicInfo",
                "top3_targets": ["ClinicInfo"],
                "is_emergency": False,
                "safety_refused": False,
                "citations": [{"doc_id": "policy:clinic_info", "title": "Clinic Hours, Contact, Location & Payments", "score": 1.0}],
                "graph_paths": [],
                "tool_calls": trace,
            }

        # STEP 4: Hybrid Vector RAG + Clinical Knowledge Graph Reasoning
        fused = self._fuse_vector_and_graph(query)
        graph_out = fused["graph_out"]
        best_target = fused["best_target"]
        top3 = fused["top3"]

        # STEP 5: Conditional Tool Calls based on Plan (Tests, Doctors, Budget, Slots)
        wants_test = any(h in q_l for h in TEST_HINTS)
        max_fee = _extract_max_fee(query)

        tests_out = _run_tool("recommend_diagnostic_tests", {"query": query}, trace)
        top_dept = graph_out["departments"][0]["department"] if graph_out["departments"] else None

        if tests_out["count"] > 0 and wants_test:
            # Explicit diagnostic test intent prioritizes test recommendation
            test_name = tests_out["tests"][0]["name"]
            best_target = test_name
            if test_name in top3:
                top3.remove(test_name)
            top3 = [test_name] + top3[:2]

        doc_out = _run_tool(
            "search_doctors",
            {"department": top_dept, "max_fee": max_fee, "query": query},
            trace,
        )

        # Check live slot availability for top matched doctor when asked
        slot_info = None
        if doc_out["doctors"] and any(h in q_l for h in SLOT_HINTS):
            slot_info = _run_tool(
                "check_slot_availability",
                {"doctor_name": doc_out["doctors"][0]["name"]},
                trace,
            )

        # STEP 6: Grounded Response Synthesis
        lines: list[str] = []
        if lang == "hi":
            lines.append("आपकी समस्या के लिए MediCare में उपलब्ध सुझाव:")
        else:
            lines.append("Based on MediCare's clinical knowledge graph, here is the best next step:")

        if wants_test and tests_out["tests"]:
            for t in tests_out["tests"][:2]:
                prep = f" (Prep: {t['instructions'][0]})" if t["instructions"] else ""
                lines.append(f"• **Lab Test:** {t['name']} — ₹{t['price']}{prep}")
            if doc_out["doctors"]:
                d = doc_out["doctors"][0]
                lines.append(f"• **Related Specialist:** {d['name']} ({d['specialization']}, ₹{d['fee']})")
            lines.append("Open **/services** to book your slot.")
        else:
            if doc_out["doctors"]:
                for d in doc_out["doctors"][:2]:
                    lines.append(f"• **{d['name']}** ({d['specialization']}, ₹{d['fee']}, ⭐ {d['rating']}) — {d['location']}")
            if tests_out["tests"]:
                t = tests_out["tests"][0]
                lines.append(f"• **Optional Diagnostic Test:** {t['name']} (₹{t['price']})")
            if slot_info and slot_info["found"] and slot_info["upcoming_slots"]:
                first = slot_info["upcoming_slots"][0]
                lines.append(f"• **Next Available Slots ({first['date']}):** {', '.join(first['times'][:3])}")
            lines.append("Open **/doctors** or **/services** to confirm your booking.")

        return {
            "reply": "\n".join(lines) + f"\n\n{self._disclaimer(lang)}",
            "predicted_intent": best_target,
            "predicted_target": best_target,
            "top3_targets": top3[:3] if top3 else [best_target],
            "is_emergency": False,
            "safety_refused": False,
            "citations": fused["citations"],
            "graph_paths": graph_out["paths"],
            "tool_calls": trace,
        }

    def run(self, query: str, mode: str = "agent_hybrid") -> dict[str, Any]:
        t0 = time.perf_counter()
        if mode == "baseline_keyword":
            result = self._run_baseline_keyword(query)
        elif mode == "vector_rag":
            result = self._run_vector_rag(query)
        elif mode == "graph_rag":
            result = self._run_graph_rag(query)
        else:
            mode = "agent_hybrid"
            result = self._run_agent_hybrid(query)

        latency_ms = round((time.perf_counter() - t0) * 1000, 3)
        result["mode"] = mode
        result["language"] = is_hindi_or_hinglish(query)
        result["latency_ms"] = latency_ms
        result["est_cost_usd"] = MODE_EST_COST_USD.get(mode, 0.0)
        return result

    async def maybe_polish_with_gemini(self, query: str, draft_result: dict[str, Any]) -> dict[str, Any]:
        """Optional live LLM synthesis when GEMINI_API_KEY is configured and safety permits."""
        api_key = os.getenv("GEMINI_API_KEY", "").strip()
        if not api_key or draft_result["is_emergency"] or draft_result["safety_refused"]:
            return draft_result

        model = os.getenv("GEMINI_MODEL", "gemini-2.0-flash").strip()
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent?key={api_key}"
        grounded_context = (
            f"Draft grounded answer:\n{draft_result['reply']}\n\n"
            f"Citations: {[c['title'] for c in draft_result['citations']]}\n"
            f"Graph paths: {draft_result['graph_paths'][:3]}"
        )
        payload = {
            "systemInstruction": {
                "parts": [{
                    "text": (
                        "You are MediCare's grounded triage assistant. Rewrite the draft answer concisely "
                        "(<110 words) in the same language as the user (Hindi, Hinglish, or English). "
                        "Do NOT add new doctors, prices, diagnoses, or medicines not present in the draft."
                    )
                }]
            },
            "contents": [{"role": "user", "parts": [{"text": f"User: {query}\n\n{grounded_context}"}]}],
            "generationConfig": {"temperature": 0.25, "maxOutputTokens": 240},
        }
        try:
            async with httpx.AsyncClient(timeout=8.0) as client:
                resp = await client.post(url, json=payload)
                if resp.status_code == 200:
                    data = resp.json()
                    text = data["candidates"][0]["content"]["parts"][0]["text"].strip()
                    if text:
                        draft_result["reply"] = text
                        draft_result["mode"] = f"agent_hybrid+gemini:{model}"
        except Exception:
            pass
        return draft_result
