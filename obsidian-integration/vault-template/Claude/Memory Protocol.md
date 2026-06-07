---
tags: [claude, protocol]
updated: 2026-06-07
---
# Memory Protocol

How Claude reads and writes memory in this vault. This note is the human-readable
companion to the `CLAUDE.md` snippet that Claude actually follows.

## Where things live

```
Claude/
├── Memory Protocol.md      ← this file
├── Index.md                ← map of content; links every project
└── Projects/
    ├── _Template/          ← copy for each new project
    │   ├── Project.md
    │   └── Sessions/Daily.md
    └── <project>/
        ├── Project.md      ← durable memory
        └── Sessions/
            └── <YYYY-MM-DD>.md
```

## What goes where

- **`Project.md`** — the durable, slowly-changing memory: overview, architecture
  and key facts, a decisions log, open threads/TODO, and a glossary. This is what
  Claude reads first to "remember" a project.
- **`Sessions/<date>.md`** — the running log of what happened. One file per day,
  one `### <time> — <topic>` block per piece of work. This is the chat history.

## The loop

1. **Start:** Claude reads `Project.md`, summarizes open threads.
2. **During:** decisions/facts → `Project.md`; activity → today's session note.
3. **End:** flush updates, bump `updated:` date, link the session note from
   `Project.md`.

## Conventions

- Dates are `YYYY-MM-DD`. Link notes with `[[wikilinks]]`.
- Keep entries terse — memory, not transcript.
- Never store secrets, tokens, or API keys here.
- New project? Copy `_Template/` to `Projects/<name>/` and add it to `Index.md`.
