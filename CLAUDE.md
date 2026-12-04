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

<!-- ASTRYX:START -->
Astryx v0.7.18 · 174 components
CLI: run every command as `npx astryx <cmd>` (shown below as `astryx ...`).

SETUP (once, in app entry e.g. main.tsx) — without these, components render unstyled:
  import "@astryxdesign/core/reset.css";
  import "@astryxdesign/core/astryx.css";

WORKFLOW — start every page from a template, never from scratch:
1. `astryx build "<idea>"` — names the template to scaffold from and the parts it lacks.
2. `astryx template <name> <path>` — scaffold it; keep its frame, gap and padding; replace the content.
3. `astryx component <Name>` to read props before using one; `astryx template <Block>` prints a block example to read for a part it lacks. Astryx names differ from other libraries: buttons, badges, tokens and tabs take their text in `label` (Text, Heading and Link take children), booleans start with `is` or `has` (`isOpen`, `isDisabled`), and every input takes `value` and `onChange`.
Changing an existing page? Keep it: skip step 2 and add components inside its sections; read a block example when it helps.
Before you deliver a build, run `astryx doctor --built <dir>`; don't deliver it if it fails.
When asked to share a page as one file, run `astryx experimental export <page.tsx>`: the file opens anywhere and its controls work; `--reverse` gets the source back.

RULES:
- No <div> — components handle all layout and spacing.
- Read `astryx docs layout` before changing a template's frame.
- Dense data = rows (Table, List/Item), not Card-wrapped lists. Badge = counts only.
- Style with component props first, then tokens (var(--color-*|--spacing-*|--radius-*)). No raw hex/px. No StyleX/Tailwind compiler here — don't use xstyle/utility classes directly. Some templates use StyleX and need a compiler plugin; see `astryx docs styling-overview`.
- Palettes and custom colors go through the theme, never :root overrides; so does a denser or roomier app, never gap and padding changes page by page. A change to one kind of part (the sidebar, its selected item, the gaps in a form) is a theme change too, not props on one page. Run `astryx theme add <slug>` to import; in code, extend an imported theme to customize it; `theme eject <slug>` only forks source. See `astryx docs theme`.
- SELF-CHECK: re-read the file; replace any raw <div>/<span>, imported .css/@apply, or hardcoded #hex/px with the component or a token.

`astryx help` lists every command. Key ones beyond the workflow:
  search "<query>"   find any component / hook / doc / template
  discover <words>   integrations you could add
  docs <topic>       getting-started, principles, tokens, theme … (`astryx docs` lists all)
  docs cli           commands and API reference
  docs authoring     build an integration package, and every field it holds
  upgrade --from <old version> --apply   run after a dependency bump
To remove this block, run `astryx init --remove-agents`, which removes it from the agent files at the project root and in the folder you run it in; from any other file it leaves, delete everything from ASTRYX:START to ASTRYX:END.
<!-- ASTRYX:END -->
