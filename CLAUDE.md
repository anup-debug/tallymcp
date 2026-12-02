# tallymcp

MCP server for TallyPrime (Python 3.12, MCP SDK 2.x `MCPServer`, httpx, uv).

## Layout
- `src/tallymcp/tally_xml.py`: build requests / parse responses. ElementTree only, never f-string XML.
- `src/tallymcp/client.py`: `TallyClient` (async HTTP) and `Settings` (env vars).
- `src/tallymcp/server.py`: tools, registered in `create_server()`.
- `tests/fake_tally.py`: fake Tally used by tests and local dev.

## Commands
- `uv run pytest -q`: tests (they start their own fake Tally)
- `uv run ruff check . && uv run ruff format .`
- `uv run python tests/fake_tally.py --port 9000`: fake Tally for manual runs

## Rules
- Tally sign convention: **debit negative, credit positive**. Convert to `Money` (Dr/Cr) only in tool output.
- Use `Decimal` for money internally; never float arithmetic for balancing.
- Every tool: `tally_` prefix, `ToolAnnotations`, described params, paging for lists, errors as actionable `ToolError`.
- Write tools: default `dry_run=True`, gated by `TALLY_ALLOW_WRITES` in `TallyClient`, and reviewed by the
  `write-safety-reviewer` agent.
- Test through the MCP `Client` (see `tests/test_server.py`), and extend `FakeTally` for new requests.
- MCP SDK is 2.x: `from mcp.server import MCPServer`, not `FastMCP`. Check context7 for current API.
- This container cannot reach a real Tally; flag new XML shapes as unverified.
