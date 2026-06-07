# Obsidian ↔ Claude integration

Store your Claude chat context and **project memory** in your Obsidian vault, so
Claude remembers what you're working on across sessions — locally *and* in
cloud/web sessions.

## The model

There is one tension to design around: **live MCP only works locally.** The
Obsidian Local REST API plugin listens on `127.0.0.1:27124`; a cloud/web Claude
session runs in an isolated container and cannot reach your home machine.

So this kit uses **two layers over one canonical store**:

```
                     ┌──────────────────────────────┐
                     │   Canonical store (markdown)   │
                     │   Claude/Projects/<name>/...   │  <- git-synced
                     └──────────────────────────────┘
                        ▲                        ▲
        live read+write │                        │ read/write + commit
        via MCP plugin  │                        │ (files in repo)
              ┌─────────┴────────┐      ┌─────────┴─────────┐
              │  LOCAL Claude    │      │  WEB / cloud Claude │
              │  (Obsidian MCP)  │      │  (git bridge)       │
              └──────────────────┘      └─────────────────────┘
```

- **Canonical store** — plain `.md` notes (one folder per project + dated session
  logs). This is the source of truth and works in every environment.
- **Local layer** — Obsidian Local REST API plugin + an MCP server. Claude reads
  and edits your vault *live* during the conversation. See [`SETUP-local.md`](SETUP-local.md).
- **Web layer** — cloud sessions read/write the same markdown files and commit
  them; Obsidian pulls via the Git plugin or Sync. See [`SETUP-web.md`](SETUP-web.md).

The glue is the **memory protocol** ([`vault-template/Claude/Memory Protocol.md`](vault-template/Claude/Memory%20Protocol.md))
plus a `CLAUDE.md` snippet ([`CLAUDE.memory.md`](CLAUDE.memory.md)) that tells
Claude — in any session — to read project memory at the start and write notes as
it works.

## Vault structure

```
<Your Vault>/
└── Claude/
    ├── Memory Protocol.md          # the rules Claude follows
    ├── Index.md                    # map-of-content linking all projects
    └── Projects/
        ├── _Template/              # copy this for each new project
        │   ├── Project.md          # rolling memory (decisions, facts, TODOs)
        │   └── Sessions/
        │       └── Daily.md        # template for a day's session note
        └── prism/
            ├── Project.md
            └── Sessions/
                └── 2026-06-07.md   # one note per day, sessions appended
```

`Project.md` is the **durable memory** (overview, architecture, decision log,
open threads). `Sessions/<date>.md` is the **chat log** — what happened each day.

## Get started

1. Copy `vault-template/Claude/` into your Obsidian vault.
2. Add the snippet from `CLAUDE.memory.md` to your `~/.claude/CLAUDE.md` (global)
   or a project `CLAUDE.md`.
3. Pick your environment:
   - Local live editing → [`SETUP-local.md`](SETUP-local.md)
   - Web/cloud sessions → [`SETUP-web.md`](SETUP-web.md)
   - Both → do both; they share the same files.

## Choosing the canonical store location

Two good options — pick based on how you want files to flow:

| Option | Where memory lives | Best when |
|---|---|---|
| **Vault-as-repo** (default) | A `Claude/` folder *inside your Obsidian vault*, with the vault under git (Obsidian Git plugin). | You want all projects' memory in one place, browsable as a knowledge graph. |
| **In-project memory** | A `.claude/memory/` folder *inside each project repo*, with the vault pointing at those folders. | You want each project's memory to travel with its code and sync via the project's own git remote (works natively in web sessions). |

See `SETUP-web.md` for how each interacts with cloud sessions.

## Sources

- [Obsidian Local REST API plugin (coddingtonbear)](https://github.com/coddingtonbear/obsidian-local-rest-api)
- [mcp-obsidian (MarkusPfundstein)](https://github.com/MarkusPfundstein/mcp-obsidian) — simplest MCP server
- [obsidian-mcp-server (cyanheads)](https://github.com/cyanheads/obsidian-mcp-server) — richer section/frontmatter editing
- [Obsidian MCP setup guide 2026](https://mcp.directory/blog/obsidian-mcp-complete-guide-2026)
- [Claude Code MCP docs](https://code.claude.com/docs/en/claude-code-on-the-web)
