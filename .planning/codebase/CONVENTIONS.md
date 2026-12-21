---
last_mapped_commit: 93b39b156ff3c7f776901ed09d7b5dbede5510dd
last_mapped_at: 2026-12-21
---
# Coding Conventions

**Analysis Date:** 2026-12-21

## Naming Patterns

**Files:**
- Executables (command entry points): lowercase with dash, no extension
  - Examples: `job`, `gate`, `route`, `dispatch`, `doctor`
- Internal modules: lowercase with underscore prefix
  - Example: `_config.py` (not meant to be run directly)
- Test files: `test_*.py`
  - Example: `tests/test_factory.py`

**Functions:**
- snake_case for all functions
- Private/internal helpers: leading underscore (e.g., `_locks`)
- Command handlers: `cmd_*` prefix
  - Examples in `factory/bin/job`: `cmd_create()`, `cmd_queue()`, `cmd_merge()`, `cmd_agents()`, `cmd_summary()`
- Helper functions: descriptive names matching their responsibility
  - Examples: `job_dir()`, `run_checks()`, `protected_changes()`, `load()`, `save()`

**Variables:**
- snake_case for all local and module variables
- Module-level constants: UPPERCASE
  - Examples: `REPO`, `FACTORY`, `JOBS`, `BIN`, `CONFIG`, `LABELS`, `BASE`, `MARKER`, `STAGES`, `REVIEWERS`, `TRANSITIONS`, `TERMINAL`, `WAITING`, `CONCURRENCY`, `TAIL`, `CHECKS`
- Job tracking: `job_id` for identifiers, `job` for dictionaries

**Types:**
- Classes: PascalCase
  - Examples: `Refused`, `ConfigTests`, `LocalFactoryTests`, `GateUnitTests`
- No type hints observed; dynamic typing throughout

## Code Style

**Formatting:**
- No `.prettierrc` or similar formatter detected
- Python 3.10+ required (enforced in `factory/bin/doctor`)
- Spaces for indentation (4 spaces standard Python)
- Docstrings used for module-level documentation (triple-quoted strings at top of scripts)

**Linting:**
- No `.eslintrc` or `pylint` configuration found
- No formatting linter configuration present
- Code relies on conventions and manual review

## Import Organization

**Order (observed pattern in `factory/bin/job`):**
1. Standard library (fcntl, json, re, subprocess, sys, datetime, timezone, pathlib)
2. Local imports (from _config import load_config)

**Example from `factory/bin/job`:**
```python
import fcntl
import json
import re
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path
from _config import load_config
```

**Path Aliases:**
- None detected; uses absolute Path from project root via `Path(__file__).resolve().parents[2]`

## Error Handling

**Primary Pattern:**
- Custom `Refused` exception class for domain-specific errors
  - Location: `factory/bin/job`, line 63
  - Used to indicate invalid state transitions or precondition failures

**Helper Function Pattern:**
- `require(cond, msg)` enforces preconditions
  - Raises `Refused` if condition is false
  - Examples: `require(len(busy) < CONCURRENCY, ...)`, `require(not missing, ...)`
  - Location: `factory/bin/job`, lines 284-286

**Exit Pattern:**
- `die(msg)` for fatal errors from CLI context
  - Prints to stderr with module prefix (`"job: {msg}"`, `"gate: {msg}"`)
  - Calls `sys.exit(1)` or `sys.exit(2)` with non-zero codes
  - Examples across `factory/bin/job`, `factory/bin/gate`, `factory/bin/dispatch`, `factory/bin/route`

**Try/Except Pattern:**
- Wraps config loading and command execution
- Catches `(OSError, ValueError, KeyError, TypeError)` as broad category
- Example from `factory/bin/job` lines 46-48:
  ```python
  try:
      CONFIG = load_config(FACTORY)
  except (OSError, ValueError) as exc:
      sys.exit(f"job: invalid configuration: {exc}")
  ```

**Subprocess Error Handling:**
- `run()` function in `factory/bin/job` lines 76-79:
  - Checks `returncode` after subprocess call
  - Raises `Refused` with captured stderr or stdout
  - Only raises if `check=True` (default)

## Logging

**Framework:** No logger framework; uses `print()` to stdout

**Patterns:**
- Status output: `print(f"{job_id}: merged PR #{job['pr']}")` — imperative messages
- Error output: `print(f"gate: {msg}", file=sys.stderr)` — module-prefixed messages
- JSON output for data: `print(json.dumps(argv))` in dispatch --print mode
- File-based audit: Job state written to JSON files, not logged

## Comments

**When to Comment:**
- Module-level docstring required for each script
  - Format: triple-quoted string at top describing usage and purpose
  - Example from `factory/bin/job` lines 7-19: Usage patterns and command descriptions

**Function Comments:**
- Docstrings for public/important functions
  - Example `load()` in `factory/bin/job` line 112: `"""Read a job, holding its lock until this process exits."""`
  - Concise one-liners for most functions

**Inline Comments:**
- Sparse; prefer self-documenting code names
- Section dividers for major regions: `# ---- Section Name ----`
  - Examples: `# ---- Job files -----`, `# ---- Sync: fields derived from files ----`, `# ---- Issue → issue.md ----`

**JSDoc/TSDoc:**
- Not applicable (Python codebase)

## Function Design

**Size:**
- Most functions 10-30 lines
- Some state-transition functions reach 50-80 lines (e.g., `advance()` in `factory/bin/job`)
- Longer functions use helper functions and clear logic sections

**Parameters:**
- Explicit positional parameters (no *args heavy usage)
- Example: `run(cmd, cwd=REPO, check=True)` with keyword defaults
- Path objects and simple strings preferred; minimal complex structures passed to functions

**Return Values:**
- Functions either modify state (return None) or return structured data
- State modification: `save(job)` modifies JSON file and returns nothing
- Data return: `load(job_id)` returns dict, `all_jobs()` returns list
- Errors returned as exceptions, not error codes (except subprocess return codes checked explicitly)

## Module Design

**Exports:**
- Scripts run `if __name__ == "__main__": main()` pattern
  - Examples: `factory/bin/job`, `factory/bin/gate`, `factory/bin/dispatch`, `factory/bin/route`, `factory/bin/doctor`
- Internal module `_config.py` exports `load_config()` function only

**Barrel Files:**
- Not used; each script/module is standalone

**Global State:**
- Module-level singletons: `_locks = {}` in `factory/bin/job`
  - Holds file locks for concurrent job access
- Lazy initialization: `_operator = None` initialized to None, then cached on first call
  - Pattern: `global _operator` in function, check `if _operator is None`

---

*Convention analysis: 2026-12-21*
