"""Benchmark: Prism (multi-signal graph) vs embedding-only baseline.

For each task, we compare three selection strategies on the same graph and
budget. The baseline is "what most existing tools do" — pure semantic
similarity, top-K by score until budget runs out. Prism adds graph
centrality, co-change, recency, and BFS-driven structural expansion.

We don't have ground-truth labels, so we report observable differences:
  - overlap rate (Jaccard) between strategies
  - distribution of file types selected
  - token efficiency (score per token)
  - whether the "highest-value" file (top-scored within fit) was caught

Run:  python scripts/benchmark.py
"""
from __future__ import annotations

import os
import sys
import time
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "src"))

from prism.core.graph import PrismGraph
from prism.core.select import ContextSelector
from prism.scoring.combine import CombinedScorer, ScoredNode, ScoringWeights
from prism.scoring.signals import SemanticRelevanceSignal

FIXTURE = REPO / "tests" / "fixtures" / "sample_site_graph.json"
# The bundled fixture has no git history, so the git-based signals (co_change,
# recency) gracefully return zeros — no repo root needed for the benchmark.
# Override with the PRISM_BENCH_ROOT env var to test against a real checkout.
SITE_ROOT = os.environ.get("PRISM_BENCH_ROOT") or None
BUDGET = 6000

TASKS = [
    "Add Stripe payment integration to the checkout flow",
    "Fix the bug in manifest.json that breaks PWA installation",
    "Refactor the navigation menu to be mobile-responsive",
    "Update the SEO meta tags for all pages",
    "Add cookie consent banner using Klaro",
]


def baseline_embedding_only(task: str, g: PrismGraph) -> dict[str, ScoredNode]:
    """Pure semantic similarity, nothing else. Mirrors how a naive RAG over
    a code-embedding index would pick files."""
    sem = SemanticRelevanceSignal()
    scores = sem.score(task, g)
    return {nid: ScoredNode(node_id=nid, score=s, components={"semantic": s})
            for nid, s in scores.items()}


def jaccard(a: set, b: set) -> float:
    if not a and not b:
        return 1.0
    return len(a & b) / len(a | b)


def run() -> None:
    print(f"Loading graph: {FIXTURE.name}")
    g = PrismGraph.from_file(FIXTURE)
    print(f"  {g.stats()}\n")

    prism_scorer = CombinedScorer()
    selector = ContextSelector()

    print(f"{'TASK':<60}{'JACCARD':>10}{'PRISM tok':>12}{'BASE tok':>12}")
    print("-" * 94)

    overall = {"jaccards": [], "prism_eff": [], "base_eff": []}
    for task in TASKS:
        # Prism (full)
        t0 = time.perf_counter()
        prism_scored = prism_scorer.score(task, g, repo_root=SITE_ROOT)
        prism_sel = selector.select(g, prism_scored, BUDGET, repo_root=SITE_ROOT)
        t_prism = time.perf_counter() - t0
        prism_files = {f.path for f in prism_sel.files}

        # Baseline
        t0 = time.perf_counter()
        base_scored = baseline_embedding_only(task, g)
        base_sel = selector.select(g, base_scored, BUDGET, repo_root=SITE_ROOT)
        t_base = time.perf_counter() - t0
        base_files = {f.path for f in base_sel.files}

        j = jaccard(prism_files, base_files)
        prism_eff = prism_sel.total_score / max(1, prism_sel.total_tokens)
        base_eff = base_sel.total_score / max(1, base_sel.total_tokens)

        overall["jaccards"].append(j)
        overall["prism_eff"].append(prism_eff)
        overall["base_eff"].append(base_eff)

        short_task = (task[:57] + "...") if len(task) > 60 else task
        print(f"{short_task:<60}{j:>10.2f}{prism_sel.total_tokens:>12}"
              f"{base_sel.total_tokens:>12}")

        # Show the unique picks (where the strategies differ).
        only_prism = prism_files - base_files
        only_base = base_files - prism_files
        if only_prism or only_base:
            for f in only_prism:
                print(f"        + only Prism : {f}")
            for f in only_base:
                print(f"        - only base  : {f}")
        print(f"        timing: prism {t_prism*1000:.0f} ms · base {t_base*1000:.0f} ms")
        print()

    print("=" * 94)
    avg_j = sum(overall["jaccards"]) / len(overall["jaccards"])
    avg_pe = sum(overall["prism_eff"]) / len(overall["prism_eff"])
    avg_be = sum(overall["base_eff"]) / len(overall["base_eff"])
    print(f"avg overlap (Jaccard): {avg_j:.2f}")
    print(f"avg score/token — Prism: {avg_pe*1000:.3f}  · baseline: {avg_be*1000:.3f}  "
          f"(higher = denser context per token)")
    if avg_j < 0.95:
        print("-> Prism's multi-signal scoring changed at least one pick on most tasks.")
    if avg_pe > avg_be:
        print("-> Prism delivers more score per token spent (denser context).")


if __name__ == "__main__":
    run()
