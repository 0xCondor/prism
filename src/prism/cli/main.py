"""Prism CLI — pipe-friendly access to context selection.

Examples:
    prism stats --graph graph.json
    prism context "fix the auth bug" --graph graph.json --root D:\\repo --budget 4000
    prism context "feature X" --paths-only | xargs claude --files
    prism explain manifest.json --task "fix PWA install" --graph graph.json --root D:\\repo

Output: human-readable by default; --json for machine parsing; --paths-only
emits just the file paths (one per line) for direct piping.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import typer
from rich.console import Console
from rich.table import Table

from prism.core.graph import PrismGraph
from prism.core.select import ContextSelector
from prism.scoring.combine import CombinedScorer

app = typer.Typer(add_completion=False, no_args_is_help=True, help="Prism — optimal context for AI agents.")
console = Console(stderr=False)


def _load(graph_path: Path) -> PrismGraph:
    if not graph_path.exists():
        typer.echo(f"error: graph file not found: {graph_path}", err=True)
        raise typer.Exit(2)
    return PrismGraph.from_file(graph_path)


@app.command()
def context(
    task: str = typer.Argument(..., help="Natural-language description of the task."),
    graph: Path = typer.Option(..., "--graph", "-g", help="Path to graphify graph.json."),
    root: Path = typer.Option(..., "--root", "-r", help="Repo filesystem root."),
    budget: int = typer.Option(4000, "--budget", "-b", min=200, help="Token budget."),
    json_output: bool = typer.Option(False, "--json", help="Emit machine-readable JSON."),
    paths_only: bool = typer.Option(False, "--paths-only", help="Print just selected file paths."),
) -> None:
    """Select the optimal files to feed to an AI agent for a given TASK."""
    g = _load(graph)
    scorer = CombinedScorer()
    selector = ContextSelector()
    scored = scorer.score(task, g, repo_root=str(root))
    sel = selector.select(g, scored, budget, repo_root=str(root))

    if paths_only:
        for f in sel.files:
            print((root / f.path).as_posix())
        return
    if json_output:
        print(json.dumps({"task": task, **sel.to_dict()}, indent=2))
        return

    console.print(f"[bold]Task:[/bold] {task}")
    console.print(f"[dim]Budget {sel.total_tokens}/{sel.budget} tokens · "
                  f"score {sel.total_score:.2f} · {len(sel.files)} files[/dim]\n")
    table = Table(show_header=True, header_style="bold")
    table.add_column("File")
    table.add_column("Tokens", justify="right")
    table.add_column("Score", justify="right")
    table.add_column("Why")
    for f in sel.files:
        why = ", ".join(f"{k}={v:.2f}" for k, v in f.top_components.items())
        table.add_row(f.path, str(f.tokens), f"{f.score:.2f}", why)
    console.print(table)
    if sel.omitted:
        console.print("\n[dim]Top omitted (would fit a larger budget):[/dim]")
        for f in sel.omitted[:5]:
            console.print(f"  [dim]·[/dim] {f.path}  [dim]{f.tokens} tok, score {f.score:.2f}[/dim]")


@app.command()
def explain(
    file_path: str = typer.Argument(..., help="The source_file (as in graph) to explain."),
    task: str = typer.Option(..., "--task", "-t", help="The task to compute explanation against."),
    graph: Path = typer.Option(..., "--graph", "-g"),
    root: Path = typer.Option(..., "--root", "-r"),
) -> None:
    """Explain why a specific file was (or would be) chosen for a task."""
    g = _load(graph)
    scorer = CombinedScorer()
    scored = scorer.score(task, g, repo_root=str(root))
    matches = g.find_by_source_file(file_path)
    if not matches:
        typer.echo(f"no nodes found for source_file={file_path!r}", err=True)
        raise typer.Exit(1)
    console.print(f"[bold]File:[/bold] {file_path}")
    console.print(f"[bold]Task:[/bold] {task}\n")
    table = Table(title=f"{len(matches)} contributing nodes")
    table.add_column("node id")
    table.add_column("label")
    table.add_column("score", justify="right")
    table.add_column("components")
    for node in matches[:25]:
        sn = scored.get(node.id)
        if sn is None:
            continue
        comps = ", ".join(f"{k}={v:.2f}" for k, v in sn.components.items())
        table.add_row(node.id[:30], node.label[:40], f"{sn.score:.2f}", comps)
    console.print(table)


@app.command()
def stats(
    graph: Path = typer.Option(..., "--graph", "-g"),
) -> None:
    """Print summary statistics about the graph."""
    g = _load(graph)
    s = g.stats()
    console.print(json.dumps(s, indent=2))


@app.command(name="serve-mcp")
def serve_mcp() -> None:
    """Run as MCP stdio server (reads PRISM_GRAPH / PRISM_REPO_ROOT from env).

    Equivalent to `python -m prism.mcp.server`. Provided here so the user
    can put a single `prism serve-mcp` command in claude_desktop_config.json.
    """
    from prism.mcp.server import main
    main()


if __name__ == "__main__":
    app()
