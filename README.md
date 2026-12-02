# tallymcp

An [MCP](https://modelcontextprotocol.io) server for **TallyPrime**. It lets Claude (or any
MCP client) read your books, such as ledgers, vouchers and the trial balance, and, if you allow it,
post vouchers. It talks to Tally's built-in XML-over-HTTP server.

## Tools

| Tool | What it does | Writes? |
|---|---|---|
| `tally_list_companies` | Companies loaded in Tally | No |
| `tally_list_ledgers` | Ledgers with group and opening/closing balance; search, group filter, paging | No |
| `tally_trial_balance` | Closing trial balance with Dr/Cr totals and difference | No |
| `tally_list_vouchers` | Vouchers in a date range with ledger lines; filter by type or ledger; paging | No |
| `tally_create_voucher` | Create a balanced voucher. **Previews by default**; posts only with `dry_run=false` *and* `TALLY_ALLOW_WRITES=1` | Yes |

Amounts are returned as `{"amount": 5000.0, "side": "Dr"}`.

## Set up TallyPrime

1. Open TallyPrime and load your company.
2. **F1 Help > Settings > Connectivity > Client/Server configuration**:
   set *TallyPrime acts as* to **Server** (or **Both**) and *Port* to **9000**.
3. Check it: open `http://localhost:9000` in a browser on that PC. You should see
   "TallyPrime Server is Running".

## Run the server

Requires [uv](https://docs.astral.sh/uv/) and Python 3.12+, on the PC running Tally
(or one that can reach it on the network).

```bash
git clone https://github.com/anup-debug/tallymcp && cd tallymcp
uv sync
uv run tallymcp            # stdio MCP server
```

Configuration (environment variables, see `.env.example`):

| Variable | Default | |
|---|---|---|
| `TALLY_URL` | `http://localhost:9000` | Tally's HTTP server |
| `TALLY_COMPANY` | none | Default company for tool calls |
| `TALLY_ALLOW_WRITES` | `0` | `1` to let `tally_create_voucher` post |
| `TALLY_TIMEOUT` | `30` | Seconds |

### Claude Desktop

Add to `claude_desktop_config.json` (on Windows: `%APPDATA%\Claude\claude_desktop_config.json`):

```json
{
  "mcpServers": {
    "tally": {
      "command": "uv",
      "args": ["run", "--directory", "C:\\path\\to\\tallymcp", "tallymcp"],
      "env": { "TALLY_URL": "http://localhost:9000", "TALLY_ALLOW_WRITES": "0" }
    }
  }
}
```

### Claude Code

This repo's `.mcp.json` already registers `tally` (plus `context7` for docs lookup).

## Develop without Tally

`tests/fake_tally.py` is a stand-in Tally with a demo company:

```bash
uv run python tests/fake_tally.py --port 9000   # in one terminal
uv run tallymcp                                  # talks to it
uv run pytest -q                                 # tests start their own fake
```

`evals/tally_eval.xml` has evaluation questions (mcp-builder format) answerable from the fake data.

> The XML request shapes follow Tally's documented integration format but have so far
> been tested only against the fake. Please try them against a real TallyPrime before
> relying on them, especially `tally_create_voucher`.

## Claude Code setup in this repo

| | |
|---|---|
| `.mcp.json` | `context7` (library docs) and this server |
| `.claude/settings.json` | Hooks, permissions, and the `claude-code-setup` + `example-skills` (mcp-builder) plugins |
| Hook: `protect_files.py` | Blocks edits to `.env*`, `uv.lock` and Tally company data files |
| Hook: `format_and_test.py` | After a Python edit: `ruff format`, `ruff check`, `pytest` |
| Skill: `tally-xml` | Tally XML formats and quirks (used automatically) |
| Skill: `/add-tool` | Adds a new tool end to end |
| Agent: `write-safety-reviewer` | Reviews anything that can write to Tally |
