# Web / cloud setup — git bridge

Cloud/web Claude sessions run in an isolated container that **cannot reach your
local Obsidian** (`127.0.0.1:27124` is your machine, not the container). So
instead of talking to the plugin, cloud Claude reads and writes the **same
markdown files** through git. Obsidian picks up the changes on your side.

Pick **one** of the two patterns below.

## Pattern A — Vault as its own git repo (recommended)

Keep your whole vault (or just its `Claude/` folder) in a Git repository.

1. **On your machine:** install the **Obsidian Git** community plugin. Point it at
   your vault repo. Enable auto-commit + auto-pull (e.g. every few minutes). This
   keeps the vault synced to a remote (GitHub/GitLab).
2. **In a web session:** add that repo to the session so Claude can edit it.
   Ask Claude to list available repos and add the vault repo, then it can
   read/write `Claude/Projects/<name>/...` and commit. Obsidian Git pulls the
   commit and your vault updates live.

```
vault-repo (GitHub)
   ├── push/pull  ──►  Obsidian Git plugin  ──►  your vault (live)
   └── clone/commit ─►  web Claude session   (edits memory notes)
```

## Pattern B — In-project memory folder

Store each project's memory **inside that project's repo** at `.claude/memory/`,
and have Obsidian point at those folders.

1. In each project, create `.claude/memory/` and commit it (it's just markdown).
   This kit's templates drop straight in — copy `vault-template/Claude/Projects/_Template/`
   contents to `.claude/memory/`.
2. **In a web session:** the project repo is already checked out, so Claude reads
   and writes `.claude/memory/Project.md` and `.claude/memory/Sessions/<date>.md`
   natively and commits with your normal flow. No extra setup.
3. **On your machine:** make these visible in Obsidian. Either:
   - add the project folder to your vault as an external folder, or
   - symlink it in: `ln -s /path/to/project/.claude/memory "<Vault>/Claude/Projects/<name>"`

This is the most seamless for "both," because the memory rides along with the
code and uses the project's existing git remote — no separate vault repo, no
tunnel.

## Pattern C — Tunnel the REST API (advanced, true live MCP in cloud)

If you genuinely want cloud Claude hitting the live plugin (not git), expose the
Local REST API over the internet with a tunnel:

1. Run a tunnel to `https://127.0.0.1:27124`, e.g.
   `cloudflared tunnel --url https://localhost:27124` (or ngrok).
2. Point a **remote/HTTP MCP** config at the public HTTPS URL, passing
   `OBSIDIAN_API_KEY`.

Trade-offs: your machine must stay on and online, and you are exposing your vault
to the internet behind an API key — keep the key strong and prefer Cloudflare
Access in front of it. For most people, **Pattern A or B is safer and simpler.**

## Keeping it in sync

Use [`scripts/memory-sync.sh`](scripts/memory-sync.sh) to pull-before / commit-after
when working with a memory repo from a web or headless session.
