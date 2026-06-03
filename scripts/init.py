"""Prism one-command setup.

Turns the multi-step manual setup (generate graph -> warm embeddings ->
write MCP config) into a single command:

    python scripts/init.py /path/to/your/repo

What it does:
    1. Runs Graphify over the target repo to build graph.json (AST-only, no LLM).
    2. Pre-computes and caches the node embeddings (so the MCP server starts fast).
    3. Prints a ready-to-paste MCP server config block for Claude Desktop /
       Claude Code / Cursor / Cline.

Requirements:
    - Python 3.10+ and the project installed (`uv pip install -e .`)
    - Graphify available on PATH, or installed via `uv tool install graphifyy`

Usage:
    python scripts/init.py <repo_path> [--budget 4000] [--no-graph]

    --no-graph   Skip Graphify (use an existing graph.json under <repo>/graphify-out)
"""
from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "src"))


def _info(msg: str) -> None:
    print(f"\033[36m[prism init]\033[0m {msg}")


def _ok(msg: str) -> None:
    print(f"\033[32m[prism init]\033[0m {msg}")


def _err(msg: str) -> None:
    print(f"\033[31m[prism init]\033[0m {msg}", file=sys.stderr)


def run_graphify(repo_path: Path) -> Path:
    """Run Graphify over repo_path; return the produced graph.json path."""
    graph_path = repo_path / "graphify-out" / "graph.json"

    graphify = shutil.which("graphify")
    if not graphify:
        # Try via uv tool (the package is published as `graphifyy`).
        uv = shutil.which("uv")
        if uv:
            cmd = [uv, "tool", "run", "--from", "graphifyy", "graphify", "update", ".", "--no-cluster"]
        else:
            _err("Graphify not found. Install it with:  uv tool install graphifyy")
            sys.exit(2)
    else:
        cmd = [graphify, "update", ".", "--no-cluster"]

    _info(f"building code graph for {repo_path} (no LLM)…")
    result = subprocess.run(cmd, cwd=repo_path, capture_output=True, text=True)
    if result.returncode != 0:
        _err(f"graphify failed:\n{result.stderr}")
        sys.exit(2)
    if not graph_path.exists():
        _err(f"graphify ran but {graph_path} was not produced")
        sys.exit(2)
    _ok(f"graph ready: {graph_path}")
    return graph_path


def warm_cache(graph_path: Path, repo_path: Path) -> None:
    """Pre-compute and persist node embeddings so the MCP server starts fast."""
    import os

    os.environ.setdefault("PRISM_GRAPH", str(graph_path))
    os.environ.setdefault("PRISM_REPO_ROOT", str(repo_path))

    from prism.core.graph import PrismGraph
    from prism.scoring.signals import SemanticRelevanceSignal

    _info("loading model and computing embeddings (first run can take ~30s)…")
    g = PrismGraph.from_file(graph_path)
    sig = SemanticRelevanceSignal()
    sig._ensure_embeddings(g)  # computes + writes <graph>.emb_cache.json
    _ok(f"embedding cache written ({len(g.nodes)} nodes)")


def print_config(graph_path: Path, repo_path: Path, budget: int) -> None:
    """Print a ready-to-paste MCP server config block."""
    uv = shutil.which("uv") or "uv"
    block = {
        "mcpServers": {
            "prism": {
                "command": uv,
                "args": ["--directory", str(REPO), "run", "python", "-m", "prism.mcp.server"],
                "env": {
                    "PRISM_GRAPH": str(graph_path),
                    "PRISM_REPO_ROOT": str(repo_path),
                    "PRISM_BUDGET": str(budget),
                    "TRANSFORMERS_OFFLINE": "1",
                    "HF_HUB_DISABLE_SYMLINKS_WARNING": "1",
                },
            }
        }
    }
    print()
    _ok("Setup complete! Add this to your MCP client config:")
    print("  • Claude Desktop:  %APPDATA%\\Claude\\claude_desktop_config.json")
    print("  • Claude Code / Cursor / Cline:  see their MCP settings\n")
    print(json.dumps(block, indent=2))
    print()
    _info("Then restart your client. Prism exposes: get_optimal_context, "
          "explain_choice, list_files, graph_stats.")


def main() -> None:
    parser = argparse.ArgumentParser(description="Prism one-command setup.")
    parser.add_argument("repo_path", type=Path, help="Path to the repo you want Prism to index.")
    parser.add_argument("--budget", type=int, default=4000, help="Default token budget (200-200000).")
    parser.add_argument("--no-graph", action="store_true",
                        help="Skip Graphify; use existing <repo>/graphify-out/graph.json.")
    args = parser.parse_args()

    repo_path = args.repo_path.resolve()
    if not repo_path.is_dir():
        _err(f"not a directory: {repo_path}")
        sys.exit(2)

    if args.no_graph:
        graph_path = repo_path / "graphify-out" / "graph.json"
        if not graph_path.exists():
            _err(f"--no-graph set but {graph_path} does not exist")
            sys.exit(2)
        _info(f"using existing graph: {graph_path}")
    else:
        graph_path = run_graphify(repo_path)

    warm_cache(graph_path, repo_path)
    print_config(graph_path, repo_path, args.budget)


if __name__ == "__main__":
    main()
