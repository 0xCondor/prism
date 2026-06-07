---
project: prism
status: active
created: 2026-06-07
updated: 2026-06-07
tags: [claude, project-memory]
---
# prism

> Optimal context selection for AI coding agents — a multi-signal code graph +
> token-budget knapsack, served over MCP.

## Overview

Picks the smallest sufficient set of files an AI agent needs for a task, within a
token budget. Runs 100% locally; exposes itself as an MCP server.

## Architecture & key facts

- Stack: Python 3.10+, `uv`, MCP server.
- Signals: semantic (0.40), centrality/PageRank (0.30), co_change (0.20), recency (0.10).
- Selection: 0/1 knapsack to maximize relevance per token.
- Graph built by `graphify` (AST-only). `scripts/init.py` does build + warm + print MCP config.

## Decisions log

- 2026-06-07 — Set up Obsidian-backed project memory for Claude. (see [[Sessions/2026-06-07]])

## Open threads / TODO

- [ ] Decide canonical store location (vault-as-repo vs in-project `.claude/memory/`).
- [ ] Add the `CLAUDE.memory.md` snippet to global `~/.claude/CLAUDE.md`.

## Glossary

- **Knapsack** — selection step maximizing total relevance under the token budget.
- **Co-change** — files that historically changed together in the same commits.

## Session log

- [[Sessions/2026-06-07]]
