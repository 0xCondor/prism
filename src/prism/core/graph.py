"""Graph loading and indexing for Prism.

Loads a Graphify-produced graph.json into NetworkX, validates the schema,
and exposes lookup indexes (by id, label, source_file, file_type, community).

Graphify schema (validated by graphify/validate.py):
    Node: {id, label, file_type, source_file, ...optional}
    Edge: {source, target, relation, confidence, source_file, ...optional}

Where:
    file_type  ∈ {"code", "document", "paper", "image"}
    confidence ∈ {"EXTRACTED", "INFERRED", "AMBIGUOUS"}

After clustering, nodes also carry a `community` attribute.
"""
from __future__ import annotations

import json
from collections import defaultdict
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Iterable

import networkx as nx

FileType = str  # "code" | "document" | "paper" | "image"
Confidence = str  # "EXTRACTED" | "INFERRED" | "AMBIGUOUS"

REQUIRED_NODE_FIELDS = {"id", "label", "file_type", "source_file"}
REQUIRED_EDGE_FIELDS = {"source", "target", "relation", "confidence", "source_file"}
VALID_FILE_TYPES = {"code", "document", "paper", "image"}
VALID_CONFIDENCE = {"EXTRACTED", "INFERRED", "AMBIGUOUS"}

# Graphify writes edges under "links" (D3 convention) but the validator and
# extract.py docs use "edges". Support both — links takes precedence.
EDGE_KEYS = ("links", "edges")

CONFIDENCE_WEIGHT: dict[str, float] = {
    "EXTRACTED": 1.0,
    "INFERRED": 0.6,
    "AMBIGUOUS": 0.25,
}


class GraphLoadError(ValueError):
    """Raised when a graph.json file is malformed or violates the schema."""


@dataclass(frozen=True, slots=True)
class Node:
    id: str
    label: str
    file_type: FileType
    source_file: str
    community: str | None = None
    extras: dict[str, Any] = field(default_factory=dict, hash=False, compare=False)


@dataclass(frozen=True, slots=True)
class Edge:
    source: str
    target: str
    relation: str
    confidence: Confidence
    source_file: str
    extras: dict[str, Any] = field(default_factory=dict, hash=False, compare=False)

    @property
    def weight(self) -> float:
        return CONFIDENCE_WEIGHT.get(self.confidence, 0.1)


class PrismGraph:
    """In-memory wrapper over a Graphify knowledge graph.

    Backed by `networkx.MultiDiGraph` so multiple relations between the same
    two nodes are preserved (e.g. `calls` AND `imports`). Stays directed
    because most code-graph relations are inherently directional.
    """

    def __init__(self, raw: dict[str, Any]) -> None:
        self._raw = raw
        self.nx: nx.MultiDiGraph = nx.MultiDiGraph()
        self._nodes: dict[str, Node] = {}
        # Indexes — built once at load time.
        self._by_label: dict[str, list[str]] = defaultdict(list)
        self._by_source_file: dict[str, list[str]] = defaultdict(list)
        self._by_file_type: dict[str, list[str]] = defaultdict(list)
        self._by_community: dict[str, list[str]] = defaultdict(list)
        self._load(raw)

    # ── construction ─────────────────────────────────────────────────────

    @classmethod
    def from_file(cls, path: str | Path) -> "PrismGraph":
        p = Path(path)
        try:
            raw = json.loads(p.read_text(encoding="utf-8"))
        except FileNotFoundError as e:
            raise GraphLoadError(f"graph.json not found at {p}") from e
        except json.JSONDecodeError as e:
            raise GraphLoadError(f"invalid JSON in {p}: {e}") from e
        return cls(raw)

    def _load(self, raw: dict[str, Any]) -> None:
        nodes_in = raw.get("nodes")
        edges_in: list[Any] | None = None
        for key in EDGE_KEYS:
            value = raw.get(key)
            if isinstance(value, list):
                edges_in = value
                break
        if not isinstance(nodes_in, list) or not nodes_in:
            raise GraphLoadError("graph.json must contain a non-empty 'nodes' list")
        if edges_in is None:
            raise GraphLoadError(
                f"graph.json must contain one of {EDGE_KEYS} as a list (may be empty)"
            )
        # Surface graphify metadata if present.
        self.input_tokens: int | None = raw.get("input_tokens")
        self.output_tokens: int | None = raw.get("output_tokens")

        # First pass — nodes.
        for raw_node in nodes_in:
            self._add_node(raw_node)

        # Second pass — edges. Skip dangling references rather than failing
        # whole load: real Graphify outputs occasionally point at pruned nodes.
        dropped = 0
        for raw_edge in edges_in:
            if not self._add_edge(raw_edge):
                dropped += 1
        self.dropped_edges = dropped

    def _add_node(self, raw_node: dict[str, Any]) -> None:
        missing = REQUIRED_NODE_FIELDS - raw_node.keys()
        if missing:
            raise GraphLoadError(f"node missing fields {missing}: {raw_node!r}")
        if raw_node["file_type"] not in VALID_FILE_TYPES:
            raise GraphLoadError(
                f"invalid file_type {raw_node['file_type']!r} on node {raw_node['id']!r}"
            )
        nid = str(raw_node["id"])
        community = raw_node.get("community")
        extras = {k: v for k, v in raw_node.items()
                  if k not in REQUIRED_NODE_FIELDS and k != "community"}
        node = Node(
            id=nid,
            label=str(raw_node["label"]),
            file_type=str(raw_node["file_type"]),
            source_file=str(raw_node["source_file"]),
            community=str(community) if community is not None else None,
            extras=extras,
        )
        self._nodes[nid] = node
        self.nx.add_node(nid, **{
            "label": node.label,
            "file_type": node.file_type,
            "source_file": node.source_file,
            "community": node.community,
        })
        self._by_label[node.label].append(nid)
        self._by_source_file[node.source_file].append(nid)
        self._by_file_type[node.file_type].append(nid)
        if node.community:
            self._by_community[node.community].append(nid)

    def _add_edge(self, raw_edge: dict[str, Any]) -> bool:
        missing = REQUIRED_EDGE_FIELDS - raw_edge.keys()
        if missing:
            raise GraphLoadError(f"edge missing fields {missing}: {raw_edge!r}")
        if raw_edge["confidence"] not in VALID_CONFIDENCE:
            raise GraphLoadError(
                f"invalid confidence {raw_edge['confidence']!r}: {raw_edge!r}"
            )
        src = str(raw_edge["source"])
        tgt = str(raw_edge["target"])
        if src not in self._nodes or tgt not in self._nodes:
            return False
        extras = {k: v for k, v in raw_edge.items() if k not in REQUIRED_EDGE_FIELDS}
        # Graphify already emits a numeric weight on each edge; respect it
        # if present, otherwise fall back to the confidence-derived default.
        explicit_weight = raw_edge.get("weight")
        edge = Edge(
            source=src,
            target=tgt,
            relation=str(raw_edge["relation"]),
            confidence=str(raw_edge["confidence"]),
            source_file=str(raw_edge["source_file"]),
            extras=extras,
        )
        weight = float(explicit_weight) if isinstance(explicit_weight, (int, float)) else edge.weight
        self.nx.add_edge(
            src, tgt,
            key=f"{edge.relation}:{edge.confidence}",
            relation=edge.relation,
            confidence=edge.confidence,
            weight=weight,
            source_file=edge.source_file,
        )
        return True

    # ── public API ───────────────────────────────────────────────────────

    @property
    def nodes(self) -> dict[str, Node]:
        return self._nodes

    def __len__(self) -> int:
        return len(self._nodes)

    def get(self, node_id: str) -> Node | None:
        return self._nodes.get(node_id)

    def find_by_label(self, label: str) -> list[Node]:
        return [self._nodes[nid] for nid in self._by_label.get(label, [])]

    def find_by_source_file(self, source_file: str) -> list[Node]:
        return [self._nodes[nid] for nid in self._by_source_file.get(source_file, [])]

    def find_by_file_type(self, file_type: str) -> list[Node]:
        return [self._nodes[nid] for nid in self._by_file_type.get(file_type, [])]

    def find_by_community(self, community: str) -> list[Node]:
        return [self._nodes[nid] for nid in self._by_community.get(community, [])]

    def labels(self) -> Iterable[str]:
        return self._by_label.keys()

    def source_files(self) -> Iterable[str]:
        return self._by_source_file.keys()

    def neighbors(self, node_id: str, *, direction: str = "both") -> set[str]:
        """Set of neighbor IDs in the given direction ('out', 'in', or 'both')."""
        if node_id not in self.nx:
            return set()
        if direction == "out":
            return set(self.nx.successors(node_id))
        if direction == "in":
            return set(self.nx.predecessors(node_id))
        return set(self.nx.successors(node_id)) | set(self.nx.predecessors(node_id))

    def edges_between(self, src: str, tgt: str) -> list[dict[str, Any]]:
        if not self.nx.has_edge(src, tgt):
            return []
        return [data for _, _, data in self.nx.edges([src], data=True) if _ == src and data]

    def stats(self) -> dict[str, Any]:
        return {
            "nodes": len(self._nodes),
            "edges": self.nx.number_of_edges(),
            "dropped_edges": getattr(self, "dropped_edges", 0),
            "file_types": {ft: len(ids) for ft, ids in self._by_file_type.items()},
            "communities": len(self._by_community),
            "unique_source_files": len(self._by_source_file),
        }
