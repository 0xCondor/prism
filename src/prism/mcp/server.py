"""Prism MCP server.

Exposes context-selection capabilities to AI agents that speak MCP
(Claude Desktop, Cursor, Cline, ...).

Tools:
    get_optimal_context   pick the best files for a task within a token budget
    explain_choice        say *why* a specific file was (or would be) chosen
    list_files            list all files known to the graph (with file_type)
    graph_stats           summary statistics about the loaded graph

Configuration (env vars — read at startup):
    PRISM_GRAPH      path to a Graphify-produced graph.json
    PRISM_REPO_ROOT  filesystem root where source_file paths resolve
    PRISM_BUDGET     default token budget when caller doesn't specify (default 4000)

The server is intentionally stateful at module level: graph + scorer + selector
are loaded once and reused across tool calls. Each tool call only re-runs the
scoring step (~150 ms post-model-warmup).
"""
from __future__ import annotations

import asyncio
import logging
import os
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Annotated

from pydantic import Field

# Log to stderr only — stdout is reserved for the JSON-RPC stream.
logging.basicConfig(
    stream=sys.stderr,
    level=os.environ.get("PRISM_LOG_LEVEL", "INFO"),
    format="%(asctime)s prism.mcp %(levelname)s %(message)s",
)
logger = logging.getLogger("prism.mcp")

# ── Lazy globals — initialized on first tool invocation. ──────────────────

_GRAPH = None
_SCORER = None
_SELECTOR = None
_REPO_ROOT: Path | None = None
_LAST_TASK: str | None = None
_LAST_SCORED: dict | None = None

# Scoring runs in a dedicated thread so it never blocks the asyncio event loop.
# FastMCP 1.x calls sync tool functions directly in the event loop, so tools
# that do heavy work must be async and use run_in_executor.
_SCORE_EXECUTOR = ThreadPoolExecutor(max_workers=1, thread_name_prefix="prism-score")


def _resolve_config() -> tuple[Path, Path, int]:
    graph_path = os.environ.get("PRISM_GRAPH")
    repo_root = os.environ.get("PRISM_REPO_ROOT")
    budget_default = int(os.environ.get("PRISM_BUDGET", "4000"))
    if not graph_path:
        raise RuntimeError(
            "PRISM_GRAPH env var is required (path to graph.json). "
            "Set it in claude_desktop_config.json under mcpServers.prism.env."
        )
    if not repo_root:
        raise RuntimeError("PRISM_REPO_ROOT env var is required (repo filesystem root).")
    gp = Path(graph_path)
    rr = Path(repo_root)
    if not gp.exists():
        raise RuntimeError(f"PRISM_GRAPH points to non-existent file: {gp}")
    if not rr.exists():
        raise RuntimeError(f"PRISM_REPO_ROOT points to non-existent dir: {rr}")
    return gp, rr, budget_default


def _ensure_loaded() -> None:
    global _GRAPH, _SCORER, _SELECTOR, _REPO_ROOT
    if _GRAPH is not None:
        return
    from prism.core.graph import PrismGraph
    from prism.core.select import ContextSelector
    from prism.scoring.combine import CombinedScorer

    gp, rr, _ = _resolve_config()
    logger.info("loading graph from %s", gp)
    _GRAPH = PrismGraph.from_file(gp)
    _REPO_ROOT = rr
    _SCORER = CombinedScorer()
    _SELECTOR = ContextSelector()
    logger.info("graph ready: %s", _GRAPH.stats())


def _score(task: str) -> dict:
    """Score all nodes for `task`. Memoizes the last result (fast repeated calls)."""
    global _LAST_TASK, _LAST_SCORED
    # Graph and model are guaranteed loaded before mcp.run() — no lazy init here.
    if task == _LAST_TASK and _LAST_SCORED is not None:
        return _LAST_SCORED
    scored = _SCORER.score(task, _GRAPH, repo_root=str(_REPO_ROOT))
    _LAST_TASK = task
    _LAST_SCORED = scored
    return scored


# ── FastMCP setup ──────────────────────────────────────────────────────────

try:
    from mcp.server.fastmcp import FastMCP
except ImportError as e:  # pragma: no cover — env
    logger.error("mcp[cli] is required: pip install 'mcp[cli]>=1.2'")
    raise

mcp = FastMCP("prism")


@mcp.tool()
async def get_optimal_context(
    task: Annotated[str, Field(description="Natural-language description of what you're trying to do.")],
    budget: Annotated[int, Field(
        description="Maximum number of tokens to spend on context.",
        ge=200, le=200000,
    )] = 4000,
) -> dict:
    """Pick the optimal files for `task` within `budget` tokens.

    Returns a list of files, each with token cost, score, and an explanation
    of why it was chosen. Also returns top omitted files (would have been
    chosen with a larger budget).
    """
    # _score() blocks on model inference and git — run it off the event loop.
    loop = asyncio.get_running_loop()
    scored = await loop.run_in_executor(_SCORE_EXECUTOR, lambda: _score(task))
    selection = _SELECTOR.select(_GRAPH, scored, budget, repo_root=str(_REPO_ROOT))
    return {
        "task": task,
        "graph_stats": _GRAPH.stats(),
        **selection.to_dict(),
        "omitted_preview": [
            {"path": f.path, "tokens": f.tokens, "score": round(f.score, 3)}
            for f in selection.omitted[:5]
        ],
    }


@mcp.tool()
async def explain_choice(
    file_path: Annotated[str, Field(description="The source_file (as it appears in the graph) to explain.")],
    task: Annotated[str, Field(description="The task for which to compute the explanation.")],
) -> dict:
    """Explain in detail why a specific file would (or wouldn't) be chosen
    for a given task. Returns score components, contributing graph nodes,
    and neighbors that boosted it.
    """
    loop = asyncio.get_running_loop()
    scored = await loop.run_in_executor(_SCORE_EXECUTOR, lambda: _score(task))
    matches = _GRAPH.find_by_source_file(file_path)
    if not matches:
        return {
            "file_path": file_path,
            "error": "no nodes found in graph for this source_file",
            "hint": "use list_files to see all known source_files",
        }
    components: dict[str, float] = {}
    contributing: list[dict] = []
    for node in matches:
        sn = scored.get(node.id)
        if sn is None:
            continue
        for k, v in sn.components.items():
            components[k] = components.get(k, 0.0) + v
        contributing.append({
            "node_id": node.id,
            "label": node.label,
            "score": round(sn.score, 3),
            "components": {k: round(v, 3) for k, v in sn.components.items()},
        })
    n = max(1, len(matches))
    components = {k: round(v / n, 3) for k, v in components.items()}
    return {
        "file_path": file_path,
        "task": task,
        "aggregate_components": components,
        "contributing_nodes": contributing[:10],
        "total_nodes_in_file": len(matches),
    }


@mcp.tool()
def list_files(
    file_type: Annotated[str | None, Field(
        description="Filter by file_type: 'code', 'document', 'paper', 'image'.",
    )] = None,
) -> dict:
    """List all source files known to the graph, optionally filtered by type."""
    _ensure_loaded()
    files: dict[str, dict] = {}
    for nid, node in _GRAPH.nodes.items():
        if file_type and node.file_type != file_type:
            continue
        f = files.setdefault(node.source_file, {
            "source_file": node.source_file,
            "file_type": node.file_type,
            "node_count": 0,
        })
        f["node_count"] += 1
    return {"files": list(files.values()), "total": len(files)}


@mcp.tool()
def graph_stats() -> dict:
    """Return summary statistics about the loaded knowledge graph."""
    _ensure_loaded()
    return _GRAPH.stats()


def main() -> None:
    try:
        _resolve_config()
    except RuntimeError as e:
        logger.error("startup failed: %s", e)
        sys.exit(2)

    # All heavy initialization happens SYNCHRONOUSLY in the main thread before
    # mcp.run(). This avoids PyTorch/OpenMP/asyncio threading deadlocks.
    # Startup takes ~25–30 s once; every tool call after that is < 1 s.

    logger.info("phase 1/3: loading graph…")
    _ensure_loaded()

    logger.info("phase 2/3: loading embeddings + sentence-transformers model…")
    try:
        _SCORER.semantic._ensure_embeddings(_GRAPH)
        logger.info("model ready")
    except Exception as e:
        logger.warning("model pre-load failed (%s); first tool call will be slow", e)

    logger.info("phase 3/3: pre-scoring (warms git signals and memoize cache)…")
    try:
        _SCORER.score("warmup", _GRAPH, repo_root=str(_REPO_ROOT))
        logger.info("all caches hot — ready")
    except Exception as e:
        logger.warning("pre-scoring failed (%s); first tool call will be slower", e)

    logger.info("starting prism MCP server (stdio)")
    mcp.run()


if __name__ == "__main__":
    main()
