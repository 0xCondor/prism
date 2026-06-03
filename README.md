# Prism

> Optimal context selection for AI coding agents — a multi-signal code graph + token-budget knapsack, served over MCP.

[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)
[![Python 3.10+](https://img.shields.io/badge/python-3.10+-blue.svg)](https://www.python.org/downloads/)
[![MCP](https://img.shields.io/badge/MCP-server-8A2BE2.svg)](https://modelcontextprotocol.io/)

Prism picks the **smallest sufficient set of files** an AI coding agent (Claude Code, Cursor, Cline, …) needs for a specific task, within a token budget. It runs **100% locally** — no cloud, no API calls, your code never leaves your machine — and exposes itself as an **MCP server** so agents can call it autonomously.

## Why

Most context tools rank files by **one signal**: embedding similarity. That ignores how code actually works:

- **Structure** — who imports what, who calls what, who extends what.
- **History** — which files have always changed together in the same commits.
- **Recency** — which files were edited last week vs. years ago.
- **Budget** — naive tools pack top-K matches until the context window overflows.

Prism combines **four signals** over a code knowledge graph, then runs a **0/1 knapsack** to maximize relevance per token spent.

```
semantic   (0.40)  — sentence-transformers MiniLM-L6, fully local
centrality (0.30)  — personalized PageRank over the code graph
co_change  (0.20)  — files that change together in git history
recency    (0.10)  — exponential decay on git mtime
```

**Measured on the bundled sample graph (296 nodes / 501 edges):**

| Metric | Prism | Embedding-only baseline |
|---|---|---|
| Score per token | 0.143 | 0.127 (**+12.6%**) |
| Jaccard overlap with baseline | 0.86 avg | — |
| Selection latency (warm) | ~160 ms | ~6 s (re-embeds each call) |

Reproduce with `python scripts/benchmark.py`.

## Quick start

Requires Python 3.10+ and [uv](https://github.com/astral-sh/uv).

```bash
# 1. Install Prism
git clone https://github.com/<you>/prism.git
cd prism
uv venv && uv pip install -e ".[dev]"

# 2. Install Graphify (builds the code graph; AST-only, no LLM)
uv tool install graphifyy

# 3. One command: build graph + warm cache + print your MCP config
python scripts/init.py /path/to/your/repo
```

`scripts/init.py` does everything in one shot and prints a ready-to-paste MCP config block. Add it to your client (Claude Desktop / Claude Code / Cursor / Cline), restart, and Prism is live.

## Use — MCP server

After `init.py` prints the config (or copy from `config/claude_desktop_config.snippet.json`), Prism exposes four tools the agent can call autonomously:

| Tool | Purpose |
|---|---|
| `get_optimal_context` | Pick the best files for a task within a token budget |
| `explain_choice` | Explain *why* a file was (or wasn't) selected |
| `list_files` | List all files known to the graph |
| `graph_stats` | Summary statistics about the loaded graph |

## Use — CLI

```bash
# stats
prism stats --graph graphify-out/graph.json

# pick files for a task
prism context "add stripe checkout endpoint" \
  --graph graphify-out/graph.json --root . --budget 4000

# just the paths, ready to pipe
prism context "..." --graph graphify-out/graph.json --root . --paths-only

# explain why a file scored well
prism explain manifest.json --task "fix PWA install" \
  --graph graphify-out/graph.json --root .
```

## Architecture

```
                                ┌────────────────────────────────┐
                                │            Prism Core           │
graph.json (Graphify) ─────────►│  Loader (NetworkX MultiDiGraph) │
task ──────────────────────────►│      │                          │
                                │      ▼                          │
                                │  Scorer (4 weighted signals)    │
                                │      │                          │
                                │      ▼                          │
                                │  BFS expansion (depth 3, decay) │
                                │      │                          │
budget (tokens) ───────────────►│  0/1 Knapsack (greedy + swap)   │
                                │      │                          │
                                │      ▼                          │
                                │  Selection → files + reasons    │
                                └──────────────┬──────────────────┘
                       ┌───────────────────────┴───────────────────────┐
                       ▼                                                ▼
               MCP Server (FastMCP)                            CLI (prism context …)
```

## How it works under the hood

1. **Graph load** — a Graphify `graph.json` is parsed into a NetworkX MultiDiGraph; dangling edges are dropped, edge confidence becomes edge weight.
2. **Scoring** — each of the four signals returns a normalized score per node; the combiner weights and sums them. The top-K semantic nodes seed the PageRank personalization vector and the co-change anchor set.
3. **Expansion** — a budget-bounded BFS pulls in structurally adjacent files with distance decay, so a high-value file drags in its close neighbors.
4. **Selection** — a 0/1 knapsack (greedy + local swap) maximizes total score subject to the token budget.

Embeddings are cached to disk next to `graph.json` (`*.emb_cache.json`), so server restarts after the first run are near-instant. The cache auto-invalidates when the graph changes.

## Tests

```bash
uv run pytest tests/ -q
```

Covers schema validation, dangling-edge handling, weight overrides, budget enforcement, and selection determinism.

## Status

Early stage — the core pipeline works end to end. Roadmap: drop the hard dependency on Graphify (native indexer), a file-watcher for auto-refresh, broader language coverage, and signal-weight tuning. Contributions and issues welcome.

## License

MIT — see [LICENSE](LICENSE).
