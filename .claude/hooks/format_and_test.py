"""PostToolUse hook: after Claude edits a Python file, format + lint it and run the tests.

Failures exit 2 so Claude sees the output and fixes the problem straight away.
"""

import json
import os
import subprocess
import sys
from pathlib import Path

data = json.load(sys.stdin)
file = data.get("tool_input", {}).get("file_path", "")
if not file.endswith(".py"):
    sys.exit(0)

root = Path(os.environ.get("CLAUDE_PROJECT_DIR", "."))
rel = Path(file).resolve()
try:
    rel = rel.relative_to(root.resolve())
except ValueError:
    sys.exit(0)  # outside the project


def run(*cmd: str) -> subprocess.CompletedProcess:
    return subprocess.run(cmd, cwd=root, capture_output=True, text=True)


run("uv", "run", "ruff", "format", str(rel))
lint = run("uv", "run", "ruff", "check", "--fix", str(rel))
if lint.returncode:
    print(f"ruff found problems in {rel}:\n{lint.stdout}", file=sys.stderr)
    sys.exit(2)

if rel.parts and rel.parts[0] in {"src", "tests"}:
    tests = run("uv", "run", "pytest", "-q", "-x", "--no-header")
    if tests.returncode:
        print(f"Tests fail after editing {rel}:\n{tests.stdout[-3000:]}", file=sys.stderr)
        sys.exit(2)
