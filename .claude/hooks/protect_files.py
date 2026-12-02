"""PreToolUse hook: stop Claude editing secrets, the lockfile, and Tally company data.

Exit code 2 blocks the tool call and shows stderr to Claude.
"""

import json
import sys
from pathlib import PurePath

# Tally company data: folders named like 10000, files *.tsf, *.900, *.1800 etc.
TALLY_DATA_SUFFIXES = {".tsf", ".900", ".1800", ".tcp", ".tbk"}

data = json.load(sys.stdin)
path = PurePath(data.get("tool_input", {}).get("file_path", ""))
name = path.name.lower()
parts = {p.lower() for p in path.parts}

reason = None
if name == ".env" or (name.startswith(".env.") and name != ".env.example"):
    reason = "it holds secrets. Edit .env.example instead and tell the user what to set."
elif name == "uv.lock":
    reason = "it is generated. Change pyproject.toml and run `uv lock` / `uv add` instead."
elif path.suffix.lower() in TALLY_DATA_SUFFIXES or "tallydata" in parts:
    reason = "it looks like Tally company data. Never modify Tally's files directly; go through the XML API."

if reason:
    print(f"Blocked edit to {path}: {reason}", file=sys.stderr)
    sys.exit(2)
