"""End-to-end smoke test of the Prism pipeline.

Loads the bundled sample graph fixture, scores it for a few sample tasks,
runs context selection within a token budget, and prints the result.

Usage:
    python scripts/smoke_pipeline.py
"""
from __future__ import annotations

import json
import sys
import time
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "src"))

from prism.core.graph import PrismGraph
from prism.core.select import ContextSelector
from prism.scoring.combine import CombinedScorer

FIXTURE = REPO / "tests" / "fixtures" / "sample_site_graph.json"
# The fixture has no git checkout, so git-based signals no-op gracefully.
SITE_ROOT = None

TASKS = [
    "Add a Stripe payment endpoint to the checkout flow",
    "Fix the bug in the manifest.json that prevents PWA install",
    "Refactor the navigation menu to be responsive",
]


def main() -> None:
    print(f"Loading graph: {FIXTURE}")
    t0 = time.perf_counter()
    g = PrismGraph.from_file(FIXTURE)
    t_load = time.perf_counter() - t0
    print(f"  loaded in {t_load*1000:.0f} ms — stats: {g.stats()}\n")

    scorer = CombinedScorer()
    selector = ContextSelector()

    for task in TASKS:
        print("=" * 78)
        print(f"TASK: {task}")
        t0 = time.perf_counter()
        scored = scorer.score(task, g, repo_root=SITE_ROOT)
        t_score = time.perf_counter() - t0
        sel = selector.select(g, scored, budget_tokens=4000, repo_root=SITE_ROOT)
        t_sel = time.perf_counter() - t0 - t_score
        print(f"  scored {len(scored)} nodes in {t_score*1000:.0f} ms")
        print(f"  selected in {t_sel*1000:.0f} ms")
        print(f"  total: {len(sel.files)} files, {sel.total_tokens}/{sel.budget} tokens, "
              f"score={sel.total_score:.2f}")
        for f in sel.files:
            cs = ", ".join(f"{k}={v:.2f}" for k, v in f.top_components.items())
            print(f"    + {f.path}  [{f.tokens} tok, score={f.score:.2f}]  ({cs})")
        if sel.omitted:
            print(f"  Top omitted (would have been chosen with bigger budget):")
            for f in sel.omitted[:3]:
                print(f"    - {f.path}  [{f.tokens} tok, score={f.score:.2f}]")
        print()

    print("SMOKE TEST COMPLETE.")


if __name__ == "__main__":
    main()
