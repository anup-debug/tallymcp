---
name: add-tool
description: Add a new Tally tool to the MCP server end to end (request builder, client method, tool, fake Tally support, tests, README).
disable-model-invocation: true
argument-hint: "<what the tool should do, e.g. 'list stock items with closing quantity'>"
---

Add a new tool to the Tally MCP server that does: **$ARGUMENTS**

Follow these steps in order. Use the `tally-xml` skill for request/response formats.

1. **Design.** Pick a `tally_<verb>_<noun>` name. Decide read vs write. Write tools must
   default to `dry_run=True`, go through `TallyClient` write methods guarded by
   `settings.allow_writes`, and use the `WRITE` annotations.
2. **Request.** Add a builder in `src/tallymcp/tally_xml.py` using ElementTree
   (prefer an inline-TDL collection via `collection_request`).
3. **Client.** Add an async method on `TallyClient` in `src/tallymcp/client.py` that
   returns plain dataclasses with `Decimal` amounts in Tally sign convention.
4. **Tool.** Register it in `create_server` in `src/tallymcp/server.py`:
   - Pydantic output model; amounts as `Money` (Dr/Cr), never raw signed numbers.
   - `Annotated[..., Field(description=...)]` on every parameter; `company: Company = None`.
   - `limit` / `offset` paging for anything that returns a list.
   - Wrap client calls in `call(...)` so `TallyError` becomes an actionable `ToolError`.
5. **Fake Tally.** Teach `tests/fake_tally.py` to answer the new request in Tally's
   response shape, with realistic sample data.
6. **Tests.** Add tests in `tests/test_server.py` through the MCP `Client` (happy path,
   filter/paging, and at least one error). For write tools also test: dry run sends
   nothing, writes disabled by default, unbalanced/invalid input rejected.
7. **Docs.** Add the tool to the table in `README.md`.
8. Run `uv run pytest -q` and `uv run ruff check .`. If the tool writes to Tally,
   ask the `write-safety-reviewer` agent to review it before finishing.
