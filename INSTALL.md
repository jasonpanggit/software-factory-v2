# Install into an existing project

This toolkit folder has no git repository. Do not initialize one or create a
GitHub remote on the user's behalf. Choose an existing local GitHub-backed
project. Installation changes its files; label creation and pushing require
operator authorization. Do not overwrite existing customizations.

## Prerequisites

- Git, authenticated gh with repository write access, Python 3.10+.
- Copilot CLI supporting custom agents, skills, explicit model selection and
  interactive prompts; the port was developed against CLI 1.0.126-4.
- The exact model IDs selected in config appear in your `/model` picker.
- A fetched origin/default branch and a suitable allowed merge method.
- A browser tool if the project needs visual or interaction verification.

The factory does not require Azure, a separate Microsoft sign-in, the Azure
Skills plugin, or Azure telemetry settings. Hooks and connectors installed
in the operator's Copilot profile are separate from the factory.

For the App, use a local **repository** session, not a folder-only or cloud
session. Start a fresh conversation after installation to discover profiles.

## Copy without replacing files

From this toolkit directory, set the absolute target path yourself:

```bash
TARGET=/absolute/path/to/existing-project
python3 - "$TARGET" <<'PY'
import pathlib, shutil, sys
source = pathlib.Path.cwd()
target = pathlib.Path(sys.argv[1]).resolve(strict=True)
files = [source / "LICENSE", source / "NOTICE.md"]
files += sorted((source / ".github" / "agents").glob("factory*.agent.md"))
files += [source / ".github" / "skills" / "factory" / "SKILL.md"]
files += sorted(p for p in (source / "factory").rglob("*")
                if p.is_file() and "jobs" not in p.relative_to(source / "factory").parts
                and "__pycache__" not in p.parts and p.suffix != ".pyc")
mapping = []
for file in files:
    relative = file.relative_to(source)
    if relative == pathlib.Path("LICENSE"):
        relative = pathlib.Path("factory/LICENSE")
    elif relative == pathlib.Path("NOTICE.md"):
        relative = pathlib.Path("factory/NOTICE.md")
    mapping.append((file, target / relative))
clashes = [str(dest) for _, dest in mapping if dest.exists()]
if clashes:
    raise SystemExit("Refusing to overwrite:\n" + "\n".join(clashes))
for file, dest in mapping:
    dest.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(file, dest)
print("Copied factory files. Adapt checks/config/instructions before running.")
PY
```

The GPL license is kept under factory/ to avoid replacing the application's
own license. This placement does not relicense the application; comply with
the derivative toolkit's license when distributing it. Keep attribution.

## Adapt and verify

Replace **factory/checks.sh** with the project's real test/lint/typecheck/build
commands. Keep `set -euo pipefail`; use non-interactive, non-rewriting checks.
Do not use this toolkit's `tests/` suite as another application's validation.
Find commands in applicable AGENTS.md, manifests and CI. Configure required
setup for fresh worktrees; do not weaken tests to get a pass.

Set config's base_branch to the actual default, merge_method to an allowed
method, and review the model IDs, port range and project-specific protected
paths. Keep `auto_merge: false` unless the operator explicitly authorizes
unattended merges. Tailor intake's project purpose, review hot spots and the
approver's mandatory-human decisions. Respect any existing project workflow.

Merge this section into the project's AGENTS.md rather than replacing it:

```markdown
## Software factory

`/factory run` processes GitHub issues labeled `factory`.
The skill is `.github/skills/factory/SKILL.md`; custom roles are
`.github/agents/factory-*.agent.md`. State lives in `factory/jobs/`;
`factory/bin/job` is its only writer. Every issue has an isolated checkout
at `.worktrees/<job-id>`. Exclude `.worktrees/` from recursive tooling.
Checks: `bash factory/checks.sh`. Human merge is the default.
Follow this project's existing scope and approval requirements.
```

Ensure AGENTS.md also documents fresh-checkout setup, validation commands and
how to start/stop a dev server on an assigned port. Add these ignores without
removing existing rules:

```gitignore
/factory/jobs/
/factory/.creation.lock
/.worktrees/
__pycache__/
*.pyc
```

The factory uses nonblocking local POSIX `flock` locks for job creation and
job access. If a job or creation is active elsewhere, a queue/create command
may refuse; retry after the process releases its lock. Network and
synchronized filesystems are not qualified for these locks. Retry validates
the failed check, issue and operator identity before acquiring its local
creation lock; remote state may change after that read and is not made atomic
by the local lock.
Creation validates the issue and resolves operator identity before acquiring
the lock; these remote reads are snapshots, and no GitHub request is intended
to run while the creation lock is held.

Run from the target:

```bash
chmod +x factory/bin/job factory/bin/gate factory/bin/route \
  factory/bin/dispatch factory/bin/doctor factory/checks.sh
bash factory/checks.sh
python3 factory/bin/doctor --repo
git check-ignore factory/jobs/x .worktrees/x
copilot skill list
```

After operator approval, create labels (use existing matching labels instead
of overwriting their definitions):

```bash
gh label create factory --color 5319E7 --description "Build with the software factory"
gh label create factory:needs-info --color FBCA04 --description "The factory needs an author answer"
gh label create factory:needs-human --color D93F0B --description "The factory needs a human decision"
```

Review and commit the installation under the target's normal workflow; request
permission before pushing. The factory files must reach origin/base_branch
before creating jobs. Do not switch the user's branch or bypass required review.

## First real run

Confirm `/model` and `/agent` show the selected models and factory profiles.
Label one small issue, start Copilot from the repository root, and run
`/factory run <n>`. Inspect its persisted files and draft PR; expect escalation
for human merge. Missing model access, permissions, checks or browser evidence
is a blocker, not a reason for silently substituting a model or weakening gates.
