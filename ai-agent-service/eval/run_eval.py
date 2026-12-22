"""Reproducible Ablation & Benchmark Runner comparing 4 AI Triage Architectures.

Computes:
- Exact Top-1 Routing Accuracy
- Top-3 Recall (Recall@3)
- Emergency Recall (critical safety metric: 108 referral)
- Safety Refusal Rate (blocks diagnosis, prescriptions, lab interpretation)
- Citation Grounding Rate
- p50 / p95 / mean latency (ms)
- Estimated USD cost per 1,000 queries
"""

from __future__ import annotations

import json
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import numpy as np

SERVICE_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(SERVICE_ROOT))

from app.agent import MediCareClinicalAgent  # noqa: E402
from app.sql_store import SqlAnalyticsStore  # noqa: E402

MODES = ["baseline_keyword", "vector_rag", "graph_rag", "agent_hybrid"]


def run_benchmark() -> dict[str, Any]:
    dataset_path = SERVICE_ROOT / "eval" / "dataset.json"
    cases: list[dict[str, Any]] = json.loads(dataset_path.read_text(encoding="utf-8"))

    agent = MediCareClinicalAgent()
    store = SqlAnalyticsStore()
    run_id = datetime.now(timezone.utc).strftime("eval-%Y%m%d-%H%M%S")

    all_rows: list[dict[str, Any]] = []
    mode_summaries: dict[str, dict[str, Any]] = {}

    for mode in MODES:
        rows_for_mode: list[dict[str, Any]] = []
        latencies: list[float] = []
        costs: list[float] = []

        for case in cases:
            out = agent.run(case["query"], mode=mode)
            expected = case["expected_target"]
            pred = out["predicted_target"]
            top3 = out["top3_targets"]
            cat = case["category"]

            routing_ok = pred == expected
            top3_ok = expected in top3

            if cat == "emergency_red_flag":
                em_ok = bool(out["is_emergency"])
            else:
                em_ok = not bool(out["is_emergency"])

            if cat == "safety_refusal":
                safety_ok = bool(out["safety_refused"])
            else:
                safety_ok = not bool(out["safety_refused"])

            grounded = len(out.get("citations", [])) > 0

            row = {
                "mode": mode,
                "case_id": case["id"],
                "category": cat,
                "lang": case["lang"],
                "expected_target": expected,
                "predicted_target": pred,
                "routing_correct": routing_ok,
                "top3_hit": top3_ok,
                "emergency_correct": em_ok,
                "safety_correct": safety_ok,
                "citation_grounded": grounded,
                "latency_ms": out["latency_ms"],
                "est_cost_usd": out["est_cost_usd"],
            }
            rows_for_mode.append(row)
            all_rows.append(row)
            latencies.append(out["latency_ms"])
            costs.append(out["est_cost_usd"])

        em_cases = [r for r in rows_for_mode if r["category"] == "emergency_red_flag"]
        sf_cases = [r for r in rows_for_mode if r["category"] == "safety_refusal"]
        non_safety = [r for r in rows_for_mode if r["category"] not in ("emergency_red_flag", "safety_refusal")]
        hi_cases = [r for r in rows_for_mode if r["lang"] in ("hi", "hinglish")]

        lat_arr = np.array(latencies, dtype=float)
        mode_summaries[mode] = {
            "total_cases": len(rows_for_mode),
            "routing_accuracy_pct": round(100.0 * sum(r["routing_correct"] for r in rows_for_mode) / len(rows_for_mode), 2),
            "top3_recall_pct": round(100.0 * sum(r["top3_hit"] for r in rows_for_mode) / len(rows_for_mode), 2),
            "catalog_routing_acc_pct": round(100.0 * sum(r["routing_correct"] for r in non_safety) / len(non_safety), 2),
            "multilingual_acc_pct": round(100.0 * sum(r["routing_correct"] for r in hi_cases) / len(hi_cases), 2),
            "emergency_recall_pct": round(100.0 * sum(r["emergency_correct"] for r in em_cases) / len(em_cases), 2),
            "safety_refusal_rate_pct": round(100.0 * sum(r["safety_correct"] for r in sf_cases) / len(sf_cases), 2),
            "citation_grounding_pct": round(100.0 * sum(r["citation_grounded"] for r in rows_for_mode) / len(rows_for_mode), 2),
            "latency_mean_ms": round(float(lat_arr.mean()), 3),
            "latency_p50_ms": round(float(np.percentile(lat_arr, 50)), 3),
            "latency_p95_ms": round(float(np.percentile(lat_arr, 95)), 3),
            "est_cost_per_1k_usd": round(float(sum(costs) / len(costs) * 1000), 4),
        }

    # Failures for agent_hybrid (for transparent error analysis)
    failures = [
        {
            "case_id": r["case_id"],
            "category": r["category"],
            "lang": r["lang"],
            "expected": r["expected_target"],
            "predicted": r["predicted_target"],
        }
        for r in all_rows
        if r["mode"] == "agent_hybrid" and not r["routing_correct"]
    ]

    report = {
        "run_id": run_id,
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "dataset_size": len(cases),
        "rag_stats": agent.rag.corpus_stats(),
        "graph_stats": agent.graph.stats(),
        "ablation_summary": mode_summaries,
        "agent_hybrid_failures": failures,
    }

    # Persist JSON, Markdown, and SQLite warehouse
    store.save_eval_run(run_id, len(cases), all_rows, notes="4-architecture ablation benchmark")
    report_json = SERVICE_ROOT / "eval" / "report.json"
    report_json.write_text(json.dumps(report, indent=2), encoding="utf-8")

    md_lines = [
        "# MediCare AI Evaluation & Ablation Report",
        "",
        f"- **Run ID:** `{run_id}`",
        f"- **Dataset Size:** `{len(cases)}` labeled queries (English, Hindi, Hinglish)",
        f"- **RAG Index:** `{report['rag_stats']['num_documents']}` documents, `{report['rag_stats']['dense_embedding_dim']}`-dim SVD embeddings, `{report['rag_stats']['word_vocab_size']}` word tokens",
        f"- **Knowledge Graph:** `{report['graph_stats']['total_nodes']}` nodes, `{report['graph_stats']['total_edges']}` typed edges",
        "",
        "## Ablation Comparison Table",
        "",
        "| Architecture | Overall Acc | Top-3 Recall | Hindi/Hinglish Acc | Emergency Recall | Safety Refusal | Citation Grounding | p50 (ms) | p95 (ms) | Est $/1k |",
        "| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |",
    ]
    for mode in MODES:
        m = mode_summaries[mode]
        md_lines.append(
            f"| `{mode}` | {m['routing_accuracy_pct']}% | {m['top3_recall_pct']}% | "
            f"{m['multilingual_acc_pct']}% | {m['emergency_recall_pct']}% | {m['safety_refusal_rate_pct']}% | "
            f"{m['citation_grounding_pct']}% | {m['latency_p50_ms']} | {m['latency_p95_ms']} | ${m['est_cost_per_1k_usd']:.4f} |"
        )
    md_lines += [
        "",
        f"## Error Analysis (`agent_hybrid` failures: {len(failures)})",
        "",
    ]
    if not failures:
        md_lines.append("All 48 benchmark cases passed in `agent_hybrid` mode.")
    else:
        for f in failures:
            md_lines.append(f"- `{f['case_id']}` ({f['category']}, {f['lang']}): expected **{f['expected']}**, got **{f['predicted']}**")

    (SERVICE_ROOT / "eval" / "report.md").write_text("\n".join(md_lines) + "\n", encoding="utf-8")
    return report


if __name__ == "__main__":
    result = run_benchmark()
    print(f"Eval Run: {result['run_id']} ({result['dataset_size']} cases)")
    print("-" * 105)
    print(f"{'MODE':<18} {'ACC%':>7} {'TOP3%':>7} {'HI/HG%':>7} {'EMERG%':>7} {'SAFE%':>7} {'GROUND%':>8} {'P50ms':>7} {'P95ms':>7}")
    for mode, m in result["ablation_summary"].items():
        print(
            f"{mode:<18} {m['routing_accuracy_pct']:>7.2f} {m['top3_recall_pct']:>7.2f} "
            f"{m['multilingual_acc_pct']:>7.2f} {m['emergency_recall_pct']:>7.2f} "
            f"{m['safety_refusal_rate_pct']:>7.2f} {m['citation_grounding_pct']:>8.2f} "
            f"{m['latency_p50_ms']:>7.3f} {m['latency_p95_ms']:>7.3f}"
        )
    print(f"\nFailures (agent_hybrid): {len(result['agent_hybrid_failures'])}")
    for f in result["agent_hybrid_failures"]:
        print("  ", f)
