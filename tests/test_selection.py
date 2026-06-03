"""Tests for the selection (BFS expansion + knapsack)."""
from __future__ import annotations

from pathlib import Path

from prism.core.graph import PrismGraph
from prism.core.select import ContextSelector, _TokenCounter
from prism.scoring.combine import ScoredNode

FIXTURE = Path(__file__).parent / "fixtures" / "sample_site_graph.json"
# The fixture has no git checkout, so git-based signals no-op gracefully.
REPO_ROOT = None


def test_token_counter_handles_missing_file(tmp_path):
    tc = _TokenCounter()
    assert tc.count_file(tmp_path / "nope.txt") == 0


def test_token_counter_caches(tmp_path):
    tc = _TokenCounter()
    p = tmp_path / "x.py"
    p.write_text("print('hello')\n" * 50)
    n1 = tc.count_file(p)
    n2 = tc.count_file(p)
    assert n1 == n2
    assert n1 > 0


def test_selection_respects_budget():
    g = PrismGraph.from_file(FIXTURE)
    selector = ContextSelector()
    # Fake scoring: top file scores higher.
    scored: dict[str, ScoredNode] = {}
    for nid, node in g.nodes.items():
        s = 0.9 if "manifest" in node.label.lower() else 0.1
        scored[nid] = ScoredNode(node_id=nid, score=s, components={"semantic": s})
    sel = selector.select(g, scored, budget_tokens=500, repo_root=REPO_ROOT)
    assert sel.total_tokens <= 500
    assert all(f.tokens <= 500 for f in sel.files)


def test_selection_zero_budget_returns_nothing():
    g = PrismGraph.from_file(FIXTURE)
    selector = ContextSelector()
    scored = {nid: ScoredNode(node_id=nid, score=0.5, components={})
              for nid in g.nodes}
    sel = selector.select(g, scored, budget_tokens=10, repo_root=REPO_ROOT)
    # Very small budget might still pick a tiny file (we have 75-token files).
    assert sel.total_tokens <= 10 or len(sel.files) == 0


def test_selection_picks_high_score_first():
    g = PrismGraph.from_file(FIXTURE)
    selector = ContextSelector()
    # Mark exactly one file as gold.
    target_file = "manifest.json"
    scored = {}
    for nid, node in g.nodes.items():
        s = 0.99 if node.source_file == target_file else 0.0
        scored[nid] = ScoredNode(node_id=nid, score=s, components={})
    sel = selector.select(g, scored, budget_tokens=1000, repo_root=REPO_ROOT)
    paths = [f.path for f in sel.files]
    assert target_file in paths


def test_selection_dict_serialization():
    g = PrismGraph.from_file(FIXTURE)
    selector = ContextSelector()
    scored = {nid: ScoredNode(node_id=nid, score=0.5, components={"semantic": 0.5})
              for nid in g.nodes}
    sel = selector.select(g, scored, budget_tokens=2000, repo_root=REPO_ROOT)
    d = sel.to_dict()
    assert "files" in d
    assert "total_tokens" in d
    assert d["budget"] == 2000
    for f in d["files"]:
        assert "path" in f and "tokens" in f and "score" in f
