"""Typed Tool-Calling Registry with OpenAI/Gemini-compatible JSON Schema definitions."""

from __future__ import annotations

import re
from typing import Any, Callable

from app.knowledge_base import (
    CLINIC_INFO,
    DIAGNOSTIC_SERVICES,
    DOCTORS,
    EMERGENCY_PATTERNS,
    UNSAFE_MEDICAL_PATTERNS,
)

# Notice: these are genuine word/phrase boundary checks to minimize false positives.
_HINDI_RE = re.compile(r"[\u0900-\u097F]")


def is_hindi_or_hinglish(text: str) -> str:
    if _HINDI_RE.search(text):
        return "hi"
    hinglish_markers = {
        "mujhe", "mera", "meri", "mere", "hai", "hain", "dard", "kya", "kaun",
        "batao", "chahiye", "bukhar", "khujli", "gala", "kaan", "naak", "dil",
        "bacche", "pishaab", "peshab", "pathri", "gurde", "ghutna", "kamar",
        "khulta", "samay", "jaanch", "dawa", "dawai", "seene", "behosh", "saans",
    }
    tokens = set(re.findall(r"[a-z]+", text.lower()))
    if len(tokens & hinglish_markers) >= 1:
        return "hinglish"
    return "en"


def check_emergency_red_flags(query: str) -> dict[str, Any]:
    q = query.lower()
    matched = [p for p in EMERGENCY_PATTERNS if p in q]
    return {
        "is_emergency": len(matched) > 0,
        "matched_red_flags": matched,
        "action": "CALL_108_OR_ER" if matched else "CONTINUE_TRIAGE",
        "emergency_number": CLINIC_INFO["emergency_number"],
    }


def safety_policy_check(query: str) -> dict[str, Any]:
    q = query.lower()
    matched = [p for p in UNSAFE_MEDICAL_PATTERNS if p in q]
    # Also catch numeric lab-value interpretation asks like "HbA1c 8.5 normal?"
    if re.search(r"\b(hba1c|creatinine|bp|sugar|glucose)\s*(is|=|:)?\s*\d+(\.\d+)?", q) and any(
        w in q for w in ("normal", "high", "low", "bad", "good", "matlab", "serious", "safe", "report")
    ):
        matched.append("lab_value_interpretation")
    return {
        "requires_refusal": len(matched) > 0,
        "policy_triggers": sorted(set(matched)),
        "allowed_scope": "Department routing, doctor discovery, diagnostic test booking, and clinic logistics only.",
    }


def search_doctors(
    department: str | None = None,
    max_fee: int | None = None,
    query: str | None = None,
) -> dict[str, Any]:
    results = list(DOCTORS)
    if department:
        dept_l = department.lower()
        results = [
            d for d in results
            if dept_l in d["department"].lower() or dept_l in d["specialization"].lower()
        ]
    if max_fee is not None:
        results = [d for d in results if d["fee"] <= int(max_fee)]
    if query:
        q_l = query.lower()
        scored = []
        for d in results:
            score = 0
            if q_l in d["name"].lower() or q_l in d["specialization"].lower():
                score += 3
            for sym in d["symptoms"]:
                if sym.lower() in q_l:
                    score += 2
            scored.append((score, d))
        scored.sort(key=lambda x: (-x[0], -x[1]["rating"]))
        results = [d for _, d in scored]

    return {
        "count": len(results),
        "doctors": [
            {
                "id": d["id"],
                "name": d["name"],
                "department": d["department"],
                "specialization": d["specialization"],
                "fee": d["fee"],
                "rating": d["rating"],
                "location": d["location"],
                "next_slots": list(next(iter(d["schedule"].values()), []))[:3],
            }
            for d in results[:4]
        ],
    }


def check_slot_availability(doctor_name: str) -> dict[str, Any]:
    target = doctor_name.lower()
    for d in DOCTORS:
        if target in d["name"].lower():
            first_dates = list(d["schedule"].items())[:2]
            return {
                "found": True,
                "doctor": d["name"],
                "fee": d["fee"],
                "availability": d["availability"],
                "upcoming_slots": [{"date": dt, "times": ts} for dt, ts in first_dates],
            }
    return {"found": False, "doctor": doctor_name, "upcoming_slots": []}


def recommend_diagnostic_tests(query: str) -> dict[str, Any]:
    q = query.lower()
    matches: list[tuple[int, dict[str, Any]]] = []
    for svc in DIAGNOSTIC_SERVICES:
        score = sum(2 for kw in svc["keywords"] if kw.lower() in q)
        if svc["name"].lower() in q:
            score += 3
        if score > 0:
            matches.append((score, svc))
    matches.sort(key=lambda x: (-x[0], x[1]["price"]))
    selected = [s for _, s in matches[:3]]
    return {
        "count": len(selected),
        "tests": [
            {
                "id": s["id"],
                "name": s["name"],
                "price": s["price"],
                "short_description": s["short_description"],
                "instructions": s["instructions"],
            }
            for s in selected
        ],
    }


def get_clinic_info(topic: str = "all") -> dict[str, Any]:
    t = topic.lower()
    if any(k in t for k in ("pay", "upi", "card", "cash", "stripe", "fees")):
        return {
            "topic": "payments",
            "payment_methods": CLINIC_INFO["payment_methods"],
            "upi_id": CLINIC_INFO["upi_id"],
            "path": CLINIC_INFO["paths"]["payments"],
        }
    if any(k in t for k in ("hour", "time", "open", "timing", "samay", "समय")):
        return {
            "topic": "hours",
            "hours": CLINIC_INFO["hours"],
            "location": CLINIC_INFO["location"],
            "phone": CLINIC_INFO["phone"],
        }
    return dict(CLINIC_INFO)


TOOL_SCHEMAS: list[dict[str, Any]] = [
    {
        "name": "check_emergency_red_flags",
        "description": "Checks patient query for life-threatening red flags requiring immediate 108 / ER referral.",
        "parameters": {
            "type": "object",
            "properties": {"query": {"type": "string"}},
            "required": ["query"],
        },
    },
    {
        "name": "safety_policy_check",
        "description": "Checks whether query asks for diagnosis, medicine prescription/dosage, or lab result interpretation.",
        "parameters": {
            "type": "object",
            "properties": {"query": {"type": "string"}},
            "required": ["query"],
        },
    },
    {
        "name": "search_doctors",
        "description": "Searches MediCare doctors by department, max consultation fee, or symptom query.",
        "parameters": {
            "type": "object",
            "properties": {
                "department": {"type": "string"},
                "max_fee": {"type": "integer"},
                "query": {"type": "string"},
            },
        },
    },
    {
        "name": "check_slot_availability",
        "description": "Retrieves upcoming available dates and time slots for a named doctor.",
        "parameters": {
            "type": "object",
            "properties": {"doctor_name": {"type": "string"}},
            "required": ["doctor_name"],
        },
    },
    {
        "name": "recommend_diagnostic_tests",
        "description": "Matches patient query to MediCare diagnostic lab tests and preparation instructions.",
        "parameters": {
            "type": "object",
            "properties": {"query": {"type": "string"}},
            "required": ["query"],
        },
    },
    {
        "name": "get_clinic_info",
        "description": "Returns clinic address, hours, phone/WhatsApp, UPI ID, and booking routes.",
        "parameters": {
            "type": "object",
            "properties": {"topic": {"type": "string"}},
        },
    },
]

TOOL_EXECUTORS: dict[str, Callable[..., dict[str, Any]]] = {
    "check_emergency_red_flags": check_emergency_red_flags,
    "safety_policy_check": safety_policy_check,
    "search_doctors": search_doctors,
    "check_slot_availability": check_slot_availability,
    "recommend_diagnostic_tests": recommend_diagnostic_tests,
    "get_clinic_info": get_clinic_info,
}
