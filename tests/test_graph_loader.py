"""Tests for the graph loader."""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from prism.core.graph import (
    PrismGraph,
    GraphLoadError,
    CONFIDENCE_WEIGHT,
)

FIXTURE = Path(__file__).parent / "fixtures" / "sample_site_graph.json"


def test_fixture_loads():
    g = PrismGraph.from_file(FIXTURE)
    assert len(g) > 0
    stats = g.stats()
    assert stats["nodes"] > 0
    assert stats["edges"] > 0


def test_fixture_has_expected_structure():
    g = PrismGraph.from_file(FIXTURE)
    stats = g.stats()
    assert "code" in stats["file_types"]
    # documents may or may not appear depending on extraction settings — but
    # at least one type must.
    assert sum(stats["file_types"].values()) == stats["nodes"]


def test_indexes_consistent():
    g = PrismGraph.from_file(FIXTURE)
    for nid, node in g.nodes.items():
        assert nid in g.find_by_label(node.label)[0:1] or any(
            n.id == nid for n in g.find_by_label(node.label)
        )
        assert any(n.id == nid for n in g.find_by_source_file(node.source_file))
        assert any(n.id == nid for n in g.find_by_file_type(node.file_type))


def test_invalid_json_raises(tmp_path):
    p = tmp_path / "broken.json"
    p.write_text("{not valid json")
    with pytest.raises(GraphLoadError):
        PrismGraph.from_file(p)


def test_missing_nodes_raises(tmp_path):
    p = tmp_path / "no_nodes.json"
    p.write_text(json.dumps({"links": []}))
    with pytest.raises(GraphLoadError):
        PrismGraph.from_file(p)


def test_dangling_edges_are_dropped(tmp_path):
    p = tmp_path / "dangling.json"
    p.write_text(json.dumps({
        "nodes": [
            {"id": "a", "label": "A", "file_type": "code", "source_file": "a.py"},
            {"id": "b", "label": "B", "file_type": "code", "source_file": "b.py"},
        ],
        "links": [
            {"source": "a", "target": "b", "relation": "calls",
             "confidence": "EXTRACTED", "source_file": "a.py"},
            {"source": "a", "target": "GHOST", "relation": "calls",
             "confidence": "EXTRACTED", "source_file": "a.py"},
        ],
    }))
    g = PrismGraph.from_file(p)
    assert g.dropped_edges == 1
    assert g.nx.number_of_edges() == 1


def test_confidence_weight_default():
    assert CONFIDENCE_WEIGHT["EXTRACTED"] > CONFIDENCE_WEIGHT["INFERRED"]
    assert CONFIDENCE_WEIGHT["INFERRED"] > CONFIDENCE_WEIGHT["AMBIGUOUS"]


def test_invalid_file_type_raises(tmp_path):
    p = tmp_path / "bad_type.json"
    p.write_text(json.dumps({
        "nodes": [{"id": "a", "label": "A", "file_type": "binary", "source_file": "a"}],
        "links": [],
    }))
    with pytest.raises(GraphLoadError, match="file_type"):
        PrismGraph.from_file(p)


def test_invalid_confidence_raises(tmp_path):
    p = tmp_path / "bad_conf.json"
    p.write_text(json.dumps({
        "nodes": [
            {"id": "a", "label": "A", "file_type": "code", "source_file": "a"},
            {"id": "b", "label": "B", "file_type": "code", "source_file": "b"},
        ],
        "links": [
            {"source": "a", "target": "b", "relation": "calls",
             "confidence": "PROBABLY", "source_file": "a"},
        ],
    }))
    with pytest.raises(GraphLoadError, match="confidence"):
        PrismGraph.from_file(p)


def test_explicit_weight_preserved(tmp_path):
    p = tmp_path / "weighted.json"
    p.write_text(json.dumps({
        "nodes": [
            {"id": "a", "label": "A", "file_type": "code", "source_file": "a"},
            {"id": "b", "label": "B", "file_type": "code", "source_file": "b"},
        ],
        "links": [
            {"source": "a", "target": "b", "relation": "calls",
             "confidence": "INFERRED", "source_file": "a", "weight": 0.42},
        ],
    }))
    g = PrismGraph.from_file(p)
    weights = [d["weight"] for _, _, d in g.nx.edges(data=True)]
    assert any(abs(w - 0.42) < 1e-6 for w in weights)


def test_supports_edges_key_alias(tmp_path):
    """Schema docs use 'edges'; actual output uses 'links'. Both must work."""
    p = tmp_path / "edges_key.json"
    p.write_text(json.dumps({
        "nodes": [
            {"id": "a", "label": "A", "file_type": "code", "source_file": "a"},
            {"id": "b", "label": "B", "file_type": "code", "source_file": "b"},
        ],
        "edges": [
            {"source": "a", "target": "b", "relation": "calls",
             "confidence": "EXTRACTED", "source_file": "a"},
        ],
    }))
    g = PrismGraph.from_file(p)
    assert g.nx.number_of_edges() == 1
