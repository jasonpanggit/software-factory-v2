---
applyTo: "factory/**,tests/**,scripts/**"
---

# Factory Python conventions

- Commands are extensionless files with dashes where needed; internal modules are `_name.py`; tests are `test_*.py`.
- Standard library only. `snake_case` functions, `UPPERCASE` constants, `cmd_*` command handlers.
- Fail closed: domain refusals raise `Refused`; `require(condition, message)` guards preconditions; check every
  `git` and `gh` return code before trusting output.
- Output is short imperative status text; errors go to stderr prefixed with the command name. Never print raw
  subprocess errors that may contain credentials.
- Tests use temporary git repositories and fake `gh`/`copilot` boundaries. No network and no model calls.
- A new module imported by the runner must be considered for the grant's pinned `factory_files`.
