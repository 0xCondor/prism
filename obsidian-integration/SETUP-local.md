# Local setup — live read+write via MCP

This gives **local** Claude Code (terminal / desktop / IDE) live access to your
vault during a conversation. Two pieces are required: the Obsidian plugin and the
MCP server. Most setup pain comes from installing one without the other.

## 1. Install the Obsidian Local REST API plugin

1. Obsidian → **Settings → Community plugins → Browse**.
2. Search **"Local REST API"** (by *coddingtonbear*), install, and **enable** it.
3. Open its settings. Copy the **API Key**.
4. Note the port: default **27124** (HTTPS, self-signed cert). Leave the server
   enabled.

> The cert is self-signed. The MCP servers below handle this; if you ever curl it
> directly, use `-k`.

## 2. Add the MCP server to Claude Code

The simplest server is `mcp-obsidian` (run via `uvx`, no install needed). From a
terminal:

```bash
claude mcp add obsidian uvx mcp-obsidian \
  -e OBSIDIAN_API_KEY=YOUR_KEY_HERE \
  -e OBSIDIAN_HOST=127.0.0.1 \
  -e OBSIDIAN_PORT=27124
```

Or paste the snippet from [`mcp/obsidian.mcp.json`](mcp/obsidian.mcp.json) into
your config (`.mcp.json` in a project, or `~/.claude.json` for global). Restart
Claude Code.

Verify with `/mcp` inside Claude Code — you should see `obsidian` connected with
tools like `get_file_contents`, `search`, `append_content`, `patch_content`.

### Want richer editing?

`cyanheads/obsidian-mcp-server` adds section-aware edits (by heading / block
ref), frontmatter field updates, folder-scoped permissions, and confirmation on
deletes. Swap the command:

```bash
claude mcp add obsidian npx @cyanheads/obsidian-mcp-server \
  -e OBSIDIAN_API_KEY=YOUR_KEY_HERE \
  -e OBSIDIAN_BASE_URL=https://127.0.0.1:27124 \
  -e OBSIDIAN_VERIFY_SSL=false
```

## 3. Wire up the memory protocol

1. Copy `vault-template/Claude/` into your vault (if you haven't).
2. Add the snippet from [`CLAUDE.memory.md`](CLAUDE.memory.md) to
   `~/.claude/CLAUDE.md`.

Now, in any local session, ask Claude to *"load project memory for <name>"* and
it will read `Claude/Projects/<name>/Project.md` via MCP, then append a session
note to `Claude/Projects/<name>/Sessions/<today>.md` as you work.

## Security notes

- The API key grants full read/write to your vault. Keep it out of git — store
  it in the MCP `env`, not in a committed file. The snippet uses a placeholder.
- The REST server is bound to `127.0.0.1`, so it is not reachable off your
  machine unless you explicitly tunnel it (see `SETUP-web.md`).
