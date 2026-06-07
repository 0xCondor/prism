<!--
  Add the block below to your ~/.claude/CLAUDE.md (global, applies everywhere)
  or to a project's CLAUDE.md. It tells Claude how to use your Obsidian-backed
  project memory. Adjust the paths to match where your canonical store lives.
-->

## Project memory (Obsidian)

I keep durable project memory in Obsidian-compatible markdown. Follow this
protocol every session.

**Store location** (use whichever applies):
- Local with MCP: vault folder `Claude/Projects/<project>/` via the `obsidian` MCP server.
- Web/in-repo: `.claude/memory/` in the current repo (read/write files directly, then commit).

**At the start of a session:**
1. Identify the project (usually the repo name).
2. Read `Project.md` for that project. If it doesn't exist, create it from the
   `_Template`. Summarize the open threads back to me in one or two lines.

**While we work:**
- When a decision is made, a fact is established, or a thread is opened/closed,
  update `Project.md` (Decisions log / Key facts / Open threads). Keep it terse.
- Append what we did to today's session note,
  `Sessions/<YYYY-MM-DD>.md` (create from the Daily template if missing). Use one
  `### <time> — <topic>` block per distinct piece of work.

**At the end (or when I say "save memory"):**
- Flush any pending updates to `Project.md` and the session note.
- Update the `updated:` frontmatter date in `Project.md`.
- Link the session note from `Project.md`'s Session log.

Keep notes concise and skimmable — this is memory, not a transcript. Don't store
secrets or API keys in these notes.
