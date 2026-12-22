"""Lightweight Clinical Knowledge Graph & GraphRAG Engine (zero external graph deps).

Models multi-hop typed relationships:
  Symptom --[ROUTES_TO]--> Department
  Symptom --[RECOMMENDS_TEST]--> DiagnosticTest
  Department --[HAS_DOCTOR]--> Doctor
  Department --[USES_TEST]--> DiagnosticTest
  Doctor --[LOCATED_AT]--> Clinic
"""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass, field
import re
from typing import Any

from app.knowledge_base import DIAGNOSTIC_SERVICES, DOCTORS


@dataclass
class GraphNode:
    node_id: str
    node_type: str
    label: str
    properties: dict[str, Any] = field(default_factory=dict)


@dataclass
class GraphEdge:
    source: str
    relation: str
    target: str
    weight: float = 1.0


class ClinicalKnowledgeGraph:
    """Directed weighted knowledge graph supporting BFS multi-hop reasoning & GraphRAG."""

    def __init__(self) -> None:
        self.nodes: dict[str, GraphNode] = {}
        self.adj: dict[str, list[GraphEdge]] = {}
        self.rev_adj: dict[str, list[GraphEdge]] = {}
        self._build_from_catalog()

    def add_node(self, node_id: str, node_type: str, label: str, **props: Any) -> None:
        if node_id not in self.nodes:
            self.nodes[node_id] = GraphNode(node_id=node_id, node_type=node_type, label=label, properties=props)
            self.adj[node_id] = []
            self.rev_adj[node_id] = []

    def add_edge(self, source: str, relation: str, target: str, weight: float = 1.0) -> None:
        edge = GraphEdge(source=source, relation=relation, target=target, weight=weight)
        self.adj[source].append(edge)
        self.rev_adj[target].append(edge)

    def _build_from_catalog(self) -> None:
        for d in DOCTORS:
            dept_id = f"dept:{d['department']}"
            doc_id = f"doctor:{d['id']}"
            loc_id = f"clinic:{d['location']}"

            self.add_node(dept_id, "Department", d["department"])
            self.add_node(
                doc_id,
                "Doctor",
                d["name"],
                fee=d["fee"],
                rating=d["rating"],
                specialization=d["specialization"],
                experience_years=d["experience_years"],
                department=d["department"],
            )
            self.add_node(loc_id, "Clinic", d["location"])

            self.add_edge(dept_id, "HAS_DOCTOR", doc_id, weight=1.0)
            self.add_edge(doc_id, "LOCATED_AT", loc_id, weight=0.6)

            for sym in d["symptoms"]:
                sym_key = sym.lower().strip()
                sym_id = f"symptom:{sym_key}"
                self.add_node(sym_id, "Symptom", sym_key)
                self.add_edge(sym_id, "ROUTES_TO", dept_id, weight=1.2)

        for s in DIAGNOSTIC_SERVICES:
            svc_id = f"service:{s['id']}"
            self.add_node(
                svc_id,
                "DiagnosticTest",
                s["name"],
                price=s["price"],
                category=s["category"],
                short_description=s["short_description"],
            )
            for dept in s["related_departments"]:
                dept_id = f"dept:{dept}"
                self.add_node(dept_id, "Department", dept)
                self.add_edge(dept_id, "USES_TEST", svc_id, weight=0.85)
                self.add_edge(svc_id, "SUPPORTS_DEPT", dept_id, weight=0.7)

            for kw in s["keywords"]:
                kw_key = kw.lower().strip()
                sym_id = f"symptom:{kw_key}"
                self.add_node(sym_id, "Symptom", kw_key)
                self.add_edge(sym_id, "RECOMMENDS_TEST", svc_id, weight=1.35)

    def match_seed_nodes(self, query: str) -> list[tuple[str, float]]:
        """Find symptom/entity seed nodes matching the user query with word-boundary safety."""
        q = query.lower().strip()
        q_tokens = set(re.findall(r"(?u)\b\w+\b", q))
        matches: list[tuple[str, float]] = []

        for node_id, node in self.nodes.items():
            if node.node_type != "Symptom":
                continue
            label = node.label
            if label.isascii():
                # Use word boundaries for ASCII symptoms so "kid" never matches "kidney"
                # and "ear" never matches "heart".
                matched_exact = re.search(rf"\b{re.escape(label)}\b", q) is not None
            else:
                matched_exact = label in q

            if matched_exact:
                score = 1.0 + min(0.8, 0.15 * len(label.split()))
                matches.append((node_id, score))
                continue

            label_tokens = set(re.findall(r"(?u)\b\w+\b", label))
            overlap = label_tokens & q_tokens
            if overlap and len(label_tokens) > 1 and len(overlap) / len(label_tokens) >= 0.5:
                matches.append((node_id, 0.55 * len(overlap) / len(label_tokens)))

        matches.sort(key=lambda x: -x[1])
        return matches[:8]

    def expand_multi_hop(
        self,
        query: str,
        max_hops: int = 2,
    ) -> dict[str, Any]:
        """Run weighted BFS from matched Symptom seeds to gather Departments, Doctors, Tests, and paths."""
        seeds = self.match_seed_nodes(query)
        dept_scores: dict[str, float] = {}
        doc_scores: dict[str, float] = {}
        test_scores: dict[str, float] = {}
        explanation_paths: list[str] = []
        visited_best: dict[str, float] = {}

        queue: deque[tuple[str, int, float, list[str]]] = deque()
        for seed_id, score in seeds:
            queue.append((seed_id, 0, score, [self.nodes[seed_id].label]))
            visited_best[seed_id] = score

        while queue:
            curr_id, depth, score, path = queue.popleft()
            if depth >= max_hops:
                continue

            for edge in self.adj.get(curr_id, []):
                nxt_node = self.nodes[edge.target]
                decay = 0.78 ** (depth + 1)
                nxt_score = score * edge.weight * decay
                nxt_path = path + [f"--[{edge.relation}]-->", nxt_node.label]

                if nxt_node.node_type == "Department":
                    dept_scores[nxt_node.label] = dept_scores.get(nxt_node.label, 0.0) + nxt_score
                elif nxt_node.node_type == "Doctor":
                    doc_scores[nxt_node.node_id] = doc_scores.get(nxt_node.node_id, 0.0) + nxt_score
                elif nxt_node.node_type == "DiagnosticTest":
                    test_scores[nxt_node.node_id] = test_scores.get(nxt_node.node_id, 0.0) + nxt_score

                if len(explanation_paths) < 8 and nxt_node.node_type in ("Department", "Doctor", "DiagnosticTest"):
                    explanation_paths.append(" ".join(nxt_path))

                if nxt_score > visited_best.get(edge.target, 0.0) and depth + 1 < max_hops:
                    visited_best[edge.target] = nxt_score
                    queue.append((edge.target, depth + 1, nxt_score, nxt_path))

        ranked_depts = sorted(dept_scores.items(), key=lambda x: -x[1])
        ranked_docs = [
            {
                "id": nid.replace("doctor:", ""),
                "name": self.nodes[nid].label,
                "score": round(sc, 4),
                **self.nodes[nid].properties,
            }
            for nid, sc in sorted(doc_scores.items(), key=lambda x: -x[1])
        ]
        ranked_tests = [
            {
                "id": nid.replace("service:", ""),
                "name": self.nodes[nid].label,
                "score": round(sc, 4),
                **self.nodes[nid].properties,
            }
            for nid, sc in sorted(test_scores.items(), key=lambda x: -x[1])
        ]

        return {
            "seed_symptoms": [{"label": self.nodes[sid].label, "score": round(sc, 3)} for sid, sc in seeds],
            "departments": [{"department": d, "score": round(sc, 4)} for d, sc in ranked_depts],
            "doctors": ranked_docs[:4],
            "diagnostic_tests": ranked_tests[:4],
            "paths": explanation_paths,
        }

    def stats(self) -> dict[str, int]:
        node_counts: dict[str, int] = {}
        for n in self.nodes.values():
            node_counts[n.node_type] = node_counts.get(n.node_type, 0) + 1
        edge_count = sum(len(edges) for edges in self.adj.values())
        return {
            "total_nodes": len(self.nodes),
            "total_edges": edge_count,
            "node_breakdown": node_counts,
        }
