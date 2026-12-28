# Design of the Copilot port

The preserved spine is deliberately small: a factory skill, eight specialist
roles, a new orchestrator profile, and standard-library Python scripts.

`job` is the only writer of job.json. It enforces legal transitions, concurrency,
quoted issue snapshots, worktree creation, feedback/resume and PR lifecycle.
`route` maps intake risk/surfaces to reviewer models and snapshots stage models.
`gate` runs the trusted main checkout's checks inside the job checkout and
rejects protected-path changes. `dispatch` is an interactive CLI adapter for
one role; `doctor` checks installation prerequisites without model calls.

The skill preserves intake -> spec -> build -> gate -> review -> approve.
A failed gate never reaches reviewers. A round with CHANGES returns to build
until max_rounds, then escalates. Feedback starts another bounded budget.
Reviewers remain distinct from the builder and from the orchestrator.

The original labels, first-line verdicts, job layout and static dashboard remain
recognizable. Reviews and decisions additionally record full commit SHAs, so
the script rejects evidence for a different revision. There is no direct SDK,
Anthropic credential, background daemon, GitHub Actions runner or deployment.

## Deliberate differences

1. GitHub-native discovery and tool/model names replace Claude runtime syntax.
2. Concurrency defaults to one; runtime-specific subagent quotas are not assumed.
3. Human merge is the default; a technical verdict is never operator permission.
4. Real gates replace the unsupported Claude stop-hook "nudge."
5. Billing is unknown rather than a fabricated zero or Claude API estimate.
6. Factory scripts/profiles/skill are protected alongside checks/config.
7. Protected additions/renames and checkout changes during checks are rejected.
8. App folder-only and cloud/remote workflows are not advertised as a working
   substitute for a local GitHub repository checkout.

## Installation and recovery

Factory code must be committed and present on the target repository's remote
base before jobs branch from it. Runtime files and `.worktrees/` are ignored.
Installations do not overwrite unrelated customizations or initialize/remap
GitHub repositories. Every target must supply its own checks.

State is local to the machine running the factory. Rerunning `/factory run`
recovers from the persisted stage and files; it does not recover running
agents across process exits. Do not run two orchestrators against the same
job store, or edit job.json by hand. Switching CLI/App on the same machine
requires stopping the old orchestrator first.

The adapted workflow inherits upstream limitations such as a queue listing
capped at 200 labeled open issues and local-machine state. It is intended for
small bounded batches, not a distributed transactional job service.
