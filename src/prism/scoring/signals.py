"""Individual scoring signals for Prism.

Each signal is a `NodeScorer` — a callable returning a float in [0, 1] per node id
for a given task. They are intentionally pluggable so we can swap, ablate, or
add signals (e.g. domain-specific) without touching the combiner.

Signals implemented here:

* SemanticRelevanceSignal — embeds the task and each node's label/source_file,
  cosine similarity. Backed by sentence-transformers (local, no API).
* GraphCentralitySignal — personalized PageRank over the graph, restarted from
  the anchor set (nodes most similar to the task). Captures "structural
  importance relative to the task".
* CoChangeSignal — pairs of files that have historically changed together
  in git get a boost. Uses the graph's source_files. Optional.
* RecencySignal — files modified more recently get a small boost. Half-life
  based on git author dates, falling back to filesystem mtime.

Every signal degrades gracefully (returns zeros) when its dependency is
missing — embeddings model unavailable, no git history, etc.
"""
from __future__ import annotations

import json
import logging
import math
import os
import subprocess
from collections import defaultdict
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Iterable, Protocol

import networkx as nx

from prism.core.graph import PrismGraph

logger = logging.getLogger(__name__)


class NodeScorer(Protocol):
    name: str

    def score(self, task: str, graph: PrismGraph) -> dict[str, float]: ...


def _normalize(values: dict[str, float]) -> dict[str, float]:
    if not values:
        return values
    vmax = max(values.values())
    if vmax <= 0:
        return {k: 0.0 for k in values}
    return {k: v / vmax for k, v in values.items()}


# ── Semantic relevance ──────────────────────────────────────────────────────

@dataclass
class SemanticRelevanceSignal:
    """Cosine similarity between a sentence-transformers embedding of the task
    and the embedding of each node's textual surface (label + source_file).

    Node embeddings are cached to disk alongside graph.json so that server
    restarts after the first run take < 1 s instead of 20-40 s.
    Cache is invalidated automatically when graph.json is modified.
    """
    model_name: str = "sentence-transformers/all-MiniLM-L6-v2"
    name: str = "semantic"

    def __post_init__(self) -> None:
        self._model = None
        self._node_emb: dict[str, "list[float]"] = {}
        self._graph_id: int | None = None

    # ── disk cache helpers ────────────────────────────────────────────────

    def _cache_path(self) -> Path | None:
        graph_env = os.environ.get("PRISM_GRAPH")
        if not graph_env:
            return None
        return Path(graph_env).with_suffix(".emb_cache.json")

    def _graph_mtime(self) -> float:
        graph_env = os.environ.get("PRISM_GRAPH")
        try:
            return Path(graph_env).stat().st_mtime if graph_env else 0.0
        except OSError:
            return 0.0

    def _try_load_cache(self, graph: PrismGraph) -> bool:
        """Return True and populate _node_emb if a valid cache exists on disk."""
        cp = self._cache_path()
        if not cp or not cp.exists():
            return False
        try:
            with open(cp, encoding="utf-8") as f:
                cache = json.load(f)
            if cache.get("model") != self.model_name:
                logger.info("embedding cache: model mismatch, recomputing")
                return False
            if cache.get("graph_mtime", 0.0) < self._graph_mtime():
                logger.info("embedding cache: graph updated, recomputing")
                return False
            cached_ids = set(cache.get("embeddings", {}).keys())
            if cached_ids != set(graph.nodes.keys()):
                logger.info("embedding cache: node set changed, recomputing")
                return False
            self._node_emb = cache["embeddings"]
            self._graph_id = id(graph)
            logger.info("embedding cache: loaded %d node embeddings from %s", len(self._node_emb), cp)
            return True
        except Exception as e:
            logger.warning("embedding cache: load failed (%s), recomputing", e)
            return False

    def _save_cache(self, graph: PrismGraph) -> None:
        cp = self._cache_path()
        if not cp:
            return
        try:
            payload = {
                "model": self.model_name,
                "graph_mtime": self._graph_mtime(),
                "embeddings": self._node_emb,
            }
            with open(cp, "w", encoding="utf-8") as f:
                json.dump(payload, f)
            logger.info("embedding cache: saved %d embeddings to %s", len(self._node_emb), cp)
        except Exception as e:
            logger.warning("embedding cache: save failed (%s), continuing without cache", e)

    # ── model helpers ─────────────────────────────────────────────────────

    def _ensure_model(self):
        if self._model is None:
            from sentence_transformers import SentenceTransformer  # heavy import
            self._model = SentenceTransformer(self.model_name)
        return self._model

    def _node_text(self, graph: PrismGraph, nid: str) -> str:
        n = graph.get(nid)
        if n is None:
            return ""
        # Compose a small text surface: label + last 3 path segments + file_type.
        path_tail = "/".join(Path(n.source_file).parts[-3:])
        return f"{n.label} [{n.file_type}] {path_tail}"

    def _ensure_embeddings(self, graph: PrismGraph) -> None:
        if id(graph) == self._graph_id and self._node_emb:
            self._ensure_model()  # model must always be loaded for task encoding
            return  # already loaded in this process
        if self._try_load_cache(graph):
            # Cache hit: embeddings loaded, but model still needs to be warmed up
            # so the first task.encode() call doesn't block on PyTorch import.
            self._ensure_model()
            return
        # Slow path: compute from scratch and save for next time.
        logger.info("embedding cache: computing embeddings for %d nodes (first run)…", len(graph.nodes))
        model = self._ensure_model()
        texts = [self._node_text(graph, nid) for nid in graph.nodes]
        embs = model.encode(texts, normalize_embeddings=True, show_progress_bar=False)
        self._node_emb = {nid: embs[i].tolist() for i, nid in enumerate(graph.nodes)}
        self._graph_id = id(graph)
        self._save_cache(graph)  # persist for future restarts

    def score(self, task: str, graph: PrismGraph) -> dict[str, float]:
        try:
            self._ensure_embeddings(graph)
            model = self._ensure_model()
        except Exception as e:  # pragma: no cover — model load failure is environment
            logger.warning("semantic signal disabled: %s", e)
            return {nid: 0.0 for nid in graph.nodes}
        task_emb = model.encode([task], normalize_embeddings=True, show_progress_bar=False)[0]
        out: dict[str, float] = {}
        for nid, vec in self._node_emb.items():
            sim = float(sum(a * b for a, b in zip(task_emb, vec)))
            # Cosine in [-1, 1]; map to [0, 1] then normalize so the most
            # relevant node always scores 1.0.
            out[nid] = max(0.0, (sim + 1.0) / 2.0)
        return _normalize(out)


# ── Graph centrality ────────────────────────────────────────────────────────

@dataclass
class GraphCentralitySignal:
    """Personalized PageRank with the random-restart distribution biased
    toward the anchor nodes (top-K by another signal, typically semantic).

    Why personalized vs vanilla PageRank: we don't want the codebase's god-
    nodes to always dominate. We want "which nodes are central *given* this
    task's anchors".
    """
    name: str = "centrality"
    alpha: float = 0.85
    max_iter: int = 100
    tol: float = 1.0e-6

    def score(
        self,
        task: str,  # unused; the personalization vector carries task info
        graph: PrismGraph,
        *,
        anchors: dict[str, float] | None = None,
    ) -> dict[str, float]:
        if graph.nx.number_of_nodes() == 0:
            return {}
        # Build personalization: uniform if no anchors, else proportional.
        if anchors:
            total = sum(anchors.values()) or 1.0
            personalization = {nid: anchors.get(nid, 0.0) / total for nid in graph.nx.nodes}
        else:
            personalization = None
        try:
            pr = nx.pagerank(
                graph.nx,
                alpha=self.alpha,
                personalization=personalization,
                max_iter=self.max_iter,
                tol=self.tol,
                weight="weight",
            )
        except nx.PowerIterationFailedConvergence:
            # Power iteration may fail to converge on tricky graphs; fall back
            # to vanilla (no personalization) which is more robust.
            pr = nx.pagerank(graph.nx, alpha=self.alpha, weight="weight")
        return _normalize(dict(pr))


# ── Co-change history ───────────────────────────────────────────────────────

@dataclass
class CoChangeSignal:
    """Boosts nodes whose source_file has historically been edited in the same
    commit as the anchor files. Uses `git log --name-only` over the repo root.

    Output is the fraction of anchor co-occurrences for the file, normalized.
    If git is unavailable or no anchors given, returns zeros (graceful no-op).

    Git log is run once per server lifetime and cached in memory to avoid
    re-running an expensive subprocess on every scoring call.
    """
    name: str = "co_change"
    max_commits: int = 500

    def __post_init__(self) -> None:
        self._cached_commits: list[set[str]] | None = None
        self._cached_repo_root: str | None = None

    def score(
        self,
        task: str,  # unused
        graph: PrismGraph,
        *,
        anchors: Iterable[str] = (),
        repo_root: str | os.PathLike | None = None,
    ) -> dict[str, float]:
        anchor_files = {graph.nodes[nid].source_file for nid in anchors if nid in graph.nodes}
        if not anchor_files or repo_root is None:
            return {nid: 0.0 for nid in graph.nodes}
        commits = self._get_commit_filesets(Path(repo_root))
        if not commits:
            return {nid: 0.0 for nid in graph.nodes}
        per_file: dict[str, int] = defaultdict(int)
        for fileset in commits:
            if fileset & anchor_files:
                for f in fileset:
                    if f not in anchor_files:
                        per_file[f] += 1
        out: dict[str, float] = {}
        for nid, node in graph.nodes.items():
            out[nid] = float(per_file.get(node.source_file, 0))
        return _normalize(out)

    def _get_commit_filesets(self, repo_root: Path) -> list[set[str]]:
        """Return cached commit filesets; run git log only on first call."""
        rr = str(repo_root)
        if self._cached_commits is not None and self._cached_repo_root == rr:
            return self._cached_commits
        self._cached_commits = self._read_commit_filesets(repo_root)
        self._cached_repo_root = rr
        logger.info("co-change signal: cached %d commits from %s", len(self._cached_commits), rr)
        return self._cached_commits

    def _read_commit_filesets(self, repo_root: Path) -> list[set[str]]:
        cmd = [
            "git", "-C", str(repo_root), "log", "--name-only", "--pretty=format:__COMMIT__",
            f"-n{self.max_commits}",
        ]
        try:
            result = subprocess.run(cmd, capture_output=True, text=True, timeout=20)
        except (FileNotFoundError, subprocess.TimeoutExpired) as e:
            logger.info("co-change signal disabled (git unavailable): %s", e)
            return []
        if result.returncode != 0:
            return []
        commits: list[set[str]] = []
        current: set[str] = set()
        for line in result.stdout.splitlines():
            if line == "__COMMIT__":
                if current:
                    commits.append(current)
                current = set()
            elif line.strip():
                current.add(line.strip())
        if current:
            commits.append(current)
        return commits


# ── Recency ─────────────────────────────────────────────────────────────────

@dataclass
class RecencySignal:
    """Exponential decay on file modification time. Recent files score higher.

    Prefers git author date; falls back to filesystem mtime; falls back to 0.

    Git log is run once per server lifetime and the result is cached in memory.
    """
    name: str = "recency"
    half_life_days: float = 30.0

    def __post_init__(self) -> None:
        self._cached_mtimes: dict[str, float] | None = None
        self._cached_repo_root: str | None = None

    def score(
        self,
        task: str,
        graph: PrismGraph,
        *,
        repo_root: str | os.PathLike | None = None,
    ) -> dict[str, float]:
        files = {n.source_file for n in graph.nodes.values()}
        mtimes = self._get_mtimes(repo_root, files) if repo_root else {}
        # Fill gaps with filesystem mtimes if we can resolve them under repo_root.
        if repo_root:
            root = Path(repo_root)
            for f in files - mtimes.keys():
                candidate = root / f
                if candidate.exists():
                    mtimes[f] = candidate.stat().st_mtime
        if not mtimes:
            return {nid: 0.0 for nid in graph.nodes}
        now = datetime.now(tz=timezone.utc).timestamp()
        decay = math.log(2) / (self.half_life_days * 86400.0)
        raw: dict[str, float] = {}
        for nid, node in graph.nodes.items():
            t = mtimes.get(node.source_file)
            raw[nid] = math.exp(-decay * (now - t)) if t is not None else 0.0
        return _normalize(raw)

    def _get_mtimes(self, repo_root: str | os.PathLike, files: set[str]) -> dict[str, float]:
        """Return cached git mtimes; run git log only on first call."""
        rr = str(repo_root)
        if self._cached_mtimes is not None and self._cached_repo_root == rr:
            return self._cached_mtimes
        self._cached_mtimes = self._git_mtimes(repo_root, files)
        self._cached_repo_root = rr
        logger.info("recency signal: cached mtimes for %d files from %s", len(self._cached_mtimes), rr)
        return self._cached_mtimes

    def _git_mtimes(self, repo_root: str | os.PathLike, files: set[str]) -> dict[str, float]:
        try:
            result = subprocess.run(
                ["git", "-C", str(repo_root), "log", "--name-only",
                 "--pretty=format:__C__ %at"],
                capture_output=True, text=True, timeout=20,
            )
        except (FileNotFoundError, subprocess.TimeoutExpired):
            return {}
        if result.returncode != 0:
            return {}
        out: dict[str, float] = {}
        current_ts: float | None = None
        for line in result.stdout.splitlines():
            if line.startswith("__C__"):
                try:
                    current_ts = float(line.split(" ", 1)[1])
                except (IndexError, ValueError):
                    current_ts = None
            elif line.strip() and current_ts is not None:
                f = line.strip()
                if f in files and f not in out:
                    out[f] = current_ts
        return out
