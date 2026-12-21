# Technology Stack

**Analysis Date:** 2026-12-21

> **Status note:** This repository is a distributable toolkit (a GPLv3 port of
> ZazenCodes' "Software Factory" from Claude Code to GitHub Copilot), not a
> running product with its own runtime deployment. It is currently an
> **unverified prototype** per `PORTING-GAPS.md`: no live model call, GitHub
> write, or end-to-end job has been executed against a real target repository.
> Findings below describe code as observed, not confirmed runtime behavior.

## Languages

**Primary:**
- Python 3 (stdlib only, no third-party packages) - `factory/bin/job`, `factory/bin/route`, `factory/bin/gate`, `factory/bin/dispatch`, `factory/bin/doctor`, `factory/bin/_config.py`, `tests/test_factory.py`
- Bash - `factory/checks.sh` (toolkit's own self-check entrypoint)

**Secondary:**
- Static HTML/CSS/JS - `factory/dashboard.html` (681 lines; a local, read-only job viewer, not inspected line-by-line in this pass)
- Markdown with YAML frontmatter - `.github/agents/*.agent.md` (8 role profiles + 1 orchestrator profile), `.github/skills/factory/SKILL.md` (these are prompt/config artifacts consumed by Copilot, not executed code)
- JSON - `factory/config.json` (toolkit configuration), `factory/jobs/<id>/job.json` (runtime state, gitignored)

## Runtime

**Environment:**
- Python 3.10+ is explicitly required and checked at runtime (`factory/bin/doctor` calls `sys.version_info < (3, 10)`)
- No `requirements.txt`, `pyproject.toml`, `package.json`, or any dependency manifest exists anywhere in the repo — confirmed by absence of these files at the root and in `factory/`
- Imports used across `factory/bin/*.py` are stdlib-only: `json`, `fcntl`, `re`, `subprocess`, `sys`, `fnmatch`, `time`, `argparse`, `shutil`, `pathlib`, `datetime` — no pip install step is needed or present

**Package Manager:**
- None. No lockfile of any kind is present.

## Frameworks

**Core:**
- None (no web framework, no application framework). The "application" is a set of CLI scripts invoked by an external AI coding agent (GitHub Copilot CLI/App) and by a human operator.

**Testing:**
- Python `unittest` (stdlib), run via `python3 -m unittest discover -s tests -v` — see `factory/checks.sh`
- Single test file: `tests/test_factory.py`, uses `runpy.run_path` to load `factory/bin/*` scripts into dict namespaces for testing without packaging them as importable modules, plus `unittest.mock.patch`/`Mock` for `gh`/`subprocess` boundaries and real temporary git repos for integration-style checks

**Build/Dev:**
- None. No bundler, transpiler, or build step. `factory/bin/*` scripts are run directly as executables (`#!/usr/bin/env python3` shebangs).

## Key Dependencies

**Critical (external CLI tools invoked via `subprocess`, not Python packages):**
- `git` - worktree creation/removal, branch management, diffing, commit inspection (`factory/bin/job`, `factory/bin/gate`)
- `gh` (GitHub CLI) - issue/PR read-write, labels, comments, auth status (`factory/bin/job`, `factory/bin/doctor`); the code assumes `gh` is already authenticated interactively — no token handling exists in-repo
- `copilot` (GitHub Copilot CLI) - launches one role's interactive session (`factory/bin/dispatch`); existence checked via `shutil.which("copilot")` but never invoked by the toolkit's own tests

**Infrastructure:**
- None (no database, no queue, no cache). All state is flat files under `factory/jobs/<job-id>/` (gitignored) plus a `.lock` file per job for advisory locking via `fcntl.flock` (`factory/bin/job`).

## Configuration

**Environment:**
- No `.env` or environment-variable-driven config was found; configuration is entirely `factory/config.json`, validated by `factory/bin/_config.py::load_config`
- `_config.py` enforces: `concurrency`/`max_rounds` positive ints, `auto_merge` must be explicit bool, `merge_method` in {merge, squash, rebase}, `models` must cover exactly {intake, spec-writer, builder, approver}, `routing` must cover exactly {low, medium, high} each requiring a `code` reviewer, `surface_reviewers` must cover exactly {ui, security}, model IDs must be non-blank/non-whitespace-padded and not Claude aliases (`fable`/`opus`/`sonnet`/`haiku` explicitly rejected), `labels` must have 3 distinct nonempty names, `protected_paths` nonempty list, `ports` positive int base/step

**Build:**
- None; `factory/checks.sh` is the only "build" artifact and it just runs the test suite. The comment in that file explicitly states a consuming project must replace it with its own real checks — the toolkit's own tests are not meant to be the gate for an installed target project.

## Platform Requirements

**Development:**
- macOS/Linux assumed (uses `fcntl`, POSIX paths, `bash` shebang); no Windows-specific handling observed
- Local git-backed checkout with a pushed `origin` remote is required before the factory can run jobs (`INSTALL.md`, `.github/skills/factory/SKILL.md` guardrails section)
- GitHub Copilot CLI ≥ roughly `1.0.126-4` is the version the port was developed/validated against (per `PORTING-GAPS.md`); no stricter version check is enforced in code beyond existence of the `copilot` binary

**Production:**
- There is no "production" deployment of this toolkit itself. Per `DESIGN.md`: "There is no direct SDK, Anthropic credential, background daemon, GitHub Actions runner or deployment." It is meant to be copied (`INSTALL.md`'s copy script) into a target repository and run locally by a human operator through Copilot CLI/App sessions.
- State is explicitly local-machine only (`DESIGN.md`: "State is local to the machine running the factory... it does not recover running agents across process exits").

---

*Stack analysis: 2026-12-21*
