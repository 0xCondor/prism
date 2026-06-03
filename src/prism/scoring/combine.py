"""Weighted combination of NodeScorer signals.

The combiner runs each signal, normalizes to [0, 1] (signals already do this),
and produces a final score per node. Weights are tunable — exposed as a
dataclass so callers can ablate signals or shift emphasis.

Default weights (sum to 1.0):
    semantic    0.40
    centrality  0.30
    co_change   0.20
    recency     0.10

The combiner picks anchors automatically: top-K nodes by the semantic signal
become the personalization vector for centrality and the seed set for
co-change. This means the call order is fixed:

    semantic → anchors → centrality, co_change, recency → combine
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Mapping

from prism.core.graph import PrismGraph
from prism.scoring.signals import (
    CoChangeSignal,
    GraphCentralitySignal,
    RecencySignal,
    SemanticRelevanceSignal,
)


@dataclass
class ScoringWeights:
    semantic: float = 0.40
    centrality: float = 0.30
    co_change: float = 0.20
    recency: float = 0.10

    def as_dict(self) -> dict[str, float]:
        return {
            "semantic": self.semantic,
            "centrality": self.centrality,
            "co_change": self.co_change,
            "recency": self.recency,
        }


@dataclass
class ScoredNode:
    node_id: str
    score: float
    components: dict[str, float] = field(default_factory=dict)

    def explain(self, top_n: int = 3) -> str:
        ordered = sorted(self.components.items(), key=lambda kv: kv[1], reverse=True)[:top_n]
        return ", ".join(f"{k}={v:.2f}" for k, v in ordered)


@dataclass
class CombinedScorer:
    weights: ScoringWeights = field(default_factory=ScoringWeights)
    anchor_count: int = 5
    semantic: SemanticRelevanceSignal = field(default_factory=SemanticRelevanceSignal)
    centrality: GraphCentralitySignal = field(default_factory=GraphCentralitySignal)
    co_change: CoChangeSignal = field(default_factory=CoChangeSignal)
    recency: RecencySignal = field(default_factory=RecencySignal)

    def score(
        self,
        task: str,
        graph: PrismGraph,
        *,
        repo_root: str | None = None,
    ) -> dict[str, ScoredNode]:
        sem = self.semantic.score(task, graph)
        anchors = self._pick_anchors(sem)
        cent = self.centrality.score(task, graph, anchors=anchors)
        cc = self.co_change.score(task, graph, anchors=anchors.keys(), repo_root=repo_root)
        rec = self.recency.score(task, graph, repo_root=repo_root)
        return self._combine(graph, sem, cent, cc, rec)

    # ── internals ────────────────────────────────────────────────────────

    def _pick_anchors(self, sem: Mapping[str, float]) -> dict[str, float]:
        ordered = sorted(sem.items(), key=lambda kv: kv[1], reverse=True)
        top = ordered[: self.anchor_count]
        # Only keep anchors with non-trivial relevance — guards against the
        # case where the task has no semantic anchor in this codebase at all.
        return {nid: s for nid, s in top if s > 0.0}

    def _combine(
        self,
        graph: PrismGraph,
        sem: Mapping[str, float],
        cent: Mapping[str, float],
        cc: Mapping[str, float],
        rec: Mapping[str, float],
    ) -> dict[str, ScoredNode]:
        w = self.weights
        out: dict[str, ScoredNode] = {}
        for nid in graph.nodes:
            s = sem.get(nid, 0.0)
            c = cent.get(nid, 0.0)
            x = cc.get(nid, 0.0)
            r = rec.get(nid, 0.0)
            total = w.semantic * s + w.centrality * c + w.co_change * x + w.recency * r
            out[nid] = ScoredNode(
                node_id=nid,
                score=total,
                components={"semantic": s, "centrality": c, "co_change": x, "recency": r},
            )
        return out
