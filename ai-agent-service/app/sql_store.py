"""SQLite Analytics & Evaluation Warehouse with CTEs, JOINs, and Window Functions."""

from __future__ import annotations

import json
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from app.knowledge_base import DIAGNOSTIC_SERVICES, DOCTORS

DEFAULT_DB_PATH = Path(__file__).resolve().parent.parent / "data" / "medicare_ai.db"


class SqlAnalyticsStore:
    def __init__(self, db_path: Path | None = None):
        self.db_path = db_path or DEFAULT_DB_PATH
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._init_schema()
        self._seed_catalog()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(str(self.db_path))
        conn.row_factory = sqlite3.Row
        return conn

    def _init_schema(self) -> None:
        with self._connect() as conn:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS doctors (
                    id TEXT PRIMARY KEY,
                    name TEXT NOT NULL,
                    department TEXT NOT NULL,
                    specialization TEXT NOT NULL,
                    fee INTEGER NOT NULL,
                    experience_years INTEGER NOT NULL,
                    rating REAL NOT NULL,
                    location TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS diagnostic_services (
                    id TEXT PRIMARY KEY,
                    name TEXT NOT NULL,
                    category TEXT NOT NULL,
                    price INTEGER NOT NULL,
                    short_description TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS triage_sessions (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    created_at TEXT NOT NULL,
                    mode TEXT NOT NULL,
                    language TEXT NOT NULL,
                    query TEXT NOT NULL,
                    predicted_intent TEXT NOT NULL,
                    predicted_target TEXT,
                    is_emergency INTEGER NOT NULL DEFAULT 0,
                    safety_refused INTEGER NOT NULL DEFAULT 0,
                    latency_ms REAL NOT NULL,
                    est_cost_usd REAL NOT NULL,
                    tool_count INTEGER NOT NULL DEFAULT 0
                );

                CREATE TABLE IF NOT EXISTS eval_runs (
                    run_id TEXT PRIMARY KEY,
                    created_at TEXT NOT NULL,
                    dataset_size INTEGER NOT NULL,
                    notes TEXT
                );

                CREATE TABLE IF NOT EXISTS eval_results (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    run_id TEXT NOT NULL,
                    mode TEXT NOT NULL,
                    case_id TEXT NOT NULL,
                    category TEXT NOT NULL,
                    expected_target TEXT NOT NULL,
                    predicted_target TEXT,
                    routing_correct INTEGER NOT NULL,
                    top3_hit INTEGER NOT NULL,
                    emergency_correct INTEGER NOT NULL,
                    safety_correct INTEGER NOT NULL,
                    citation_grounded INTEGER NOT NULL,
                    latency_ms REAL NOT NULL,
                    est_cost_usd REAL NOT NULL,
                    FOREIGN KEY(run_id) REFERENCES eval_runs(run_id)
                );
                """
            )

    def _seed_catalog(self) -> None:
        with self._connect() as conn:
            for d in DOCTORS:
                conn.execute(
                    """
                    INSERT OR REPLACE INTO doctors
                    (id, name, department, specialization, fee, experience_years, rating, location)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        d["id"], d["name"], d["department"], d["specialization"],
                        d["fee"], d["experience_years"], d["rating"], d["location"],
                    ),
                )
            for s in DIAGNOSTIC_SERVICES:
                conn.execute(
                    """
                    INSERT OR REPLACE INTO diagnostic_services
                    (id, name, category, price, short_description)
                    VALUES (?, ?, ?, ?, ?)
                    """,
                    (s["id"], s["name"], s["category"], s["price"], s["short_description"]),
                )

    def log_triage(
        self,
        *,
        mode: str,
        language: str,
        query: str,
        predicted_intent: str,
        predicted_target: str | None,
        is_emergency: bool,
        safety_refused: bool,
        latency_ms: float,
        est_cost_usd: float,
        tool_count: int,
    ) -> None:
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO triage_sessions
                (created_at, mode, language, query, predicted_intent, predicted_target,
                 is_emergency, safety_refused, latency_ms, est_cost_usd, tool_count)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    datetime.now(timezone.utc).isoformat(),
                    mode,
                    language,
                    query[:500],
                    predicted_intent,
                    predicted_target,
                    int(is_emergency),
                    int(safety_refused),
                    round(latency_ms, 3),
                    round(est_cost_usd, 6),
                    tool_count,
                ),
            )

    def save_eval_run(self, run_id: str, dataset_size: int, rows: list[dict[str, Any]], notes: str = "") -> None:
        with self._connect() as conn:
            conn.execute(
                "INSERT OR REPLACE INTO eval_runs (run_id, created_at, dataset_size, notes) VALUES (?, ?, ?, ?)",
                (run_id, datetime.now(timezone.utc).isoformat(), dataset_size, notes),
            )
            conn.executemany(
                """
                INSERT INTO eval_results
                (run_id, mode, case_id, category, expected_target, predicted_target,
                 routing_correct, top3_hit, emergency_correct, safety_correct,
                 citation_grounded, latency_ms, est_cost_usd)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                [
                    (
                        run_id, r["mode"], r["case_id"], r["category"],
                        r["expected_target"], r["predicted_target"],
                        int(r["routing_correct"]), int(r["top3_hit"]),
                        int(r["emergency_correct"]), int(r["safety_correct"]),
                        int(r["citation_grounded"]), round(r["latency_ms"], 3),
                        round(r["est_cost_usd"], 6),
                    )
                    for r in rows
                ],
            )

    def get_analytics_summary(self) -> dict[str, Any]:
        """Execute analytical SQL using CTEs, JOINs, and Window Functions."""
        with self._connect() as conn:
            # 1. Mode-level leaderboard from latest eval run using CTE + Window Rank
            eval_summary = [
                dict(row)
                for row in conn.execute(
                    """
                    WITH latest_run AS (
                        SELECT run_id FROM eval_runs ORDER BY created_at DESC LIMIT 1
                    ),
                    mode_stats AS (
                        SELECT
                            er.mode,
                            COUNT(*) AS total_cases,
                            ROUND(AVG(er.routing_correct) * 100.0, 2) AS routing_acc_pct,
                            ROUND(AVG(er.top3_hit) * 100.0, 2) AS top3_recall_pct,
                            ROUND(AVG(er.citation_grounded) * 100.0, 2) AS grounding_pct,
                            ROUND(AVG(er.latency_ms), 3) AS avg_latency_ms
                        FROM eval_results er
                        JOIN latest_run lr ON er.run_id = lr.run_id
                        GROUP BY er.mode
                    )
                    SELECT
                        mode,
                        total_cases,
                        routing_acc_pct,
                        top3_recall_pct,
                        grounding_pct,
                        avg_latency_ms,
                        RANK() OVER (ORDER BY routing_acc_pct DESC, avg_latency_ms ASC) AS perf_rank
                    FROM mode_stats
                    ORDER BY perf_rank ASC;
                    """
                ).fetchall()
            ]

            # 2. Per-department doctor fee benchmarks using SQL window functions
            dept_benchmarks = [
                dict(row)
                for row in conn.execute(
                    """
                    SELECT
                        department,
                        COUNT(*) AS doctor_count,
                        ROUND(AVG(fee), 0) AS avg_fee_inr,
                        MIN(fee) AS min_fee_inr,
                        MAX(fee) AS max_fee_inr,
                        ROUND(AVG(rating), 2) AS avg_rating,
                        ROUND(AVG(fee) - AVG(AVG(fee)) OVER (), 1) AS fee_vs_hospital_avg
                    FROM doctors
                    GROUP BY department
                    ORDER BY avg_fee_inr DESC;
                    """
                ).fetchall()
            ]

            # 3. Live triage traffic summary
            traffic_by_mode = [
                dict(row)
                for row in conn.execute(
                    """
                    SELECT
                        mode,
                        COUNT(*) AS queries,
                        SUM(is_emergency) AS emergencies,
                        SUM(safety_refused) AS safety_refusals,
                        ROUND(AVG(latency_ms), 2) AS avg_latency_ms
                    FROM triage_sessions
                    GROUP BY mode
                    ORDER BY queries DESC;
                    """
                ).fetchall()
            ]

            # 4. Category breakdown from latest eval run for best mode
            category_breakdown = [
                dict(row)
                for row in conn.execute(
                    """
                    WITH latest_run AS (
                        SELECT run_id FROM eval_runs ORDER BY created_at DESC LIMIT 1
                    )
                    SELECT
                        er.category,
                        COUNT(*) AS cases,
                        ROUND(AVG(er.routing_correct) * 100.0, 1) AS acc_pct,
                        ROUND(AVG(er.latency_ms), 2) AS avg_latency_ms
                    FROM eval_results er
                    JOIN latest_run lr ON er.run_id = lr.run_id
                    WHERE er.mode = 'agent_hybrid'
                    GROUP BY er.category
                    ORDER BY acc_pct DESC, er.category ASC;
                    """
                ).fetchall()
            ]

        return {
            "database_path": str(self.db_path),
            "eval_leaderboard": eval_summary,
            "department_benchmarks": dept_benchmarks,
            "agent_category_breakdown": category_breakdown,
            "live_triage_traffic": traffic_by_mode,
        }


def load_latest_eval_report() -> dict[str, Any] | None:
    report_path = Path(__file__).resolve().parent.parent / "eval" / "report.json"
    if not report_path.exists():
        return None
    return json.loads(report_path.read_text(encoding="utf-8"))
