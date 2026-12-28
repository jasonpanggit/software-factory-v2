---
phase: 02-single-issue-pipeline-dashboard
plan: 01
status: complete
---

# Gate A evidence

T001–T004 are implemented for the synthetic, CLI-only sandbox proof.
The runner processes one nominated issue and never uses the legacy queue.
It persists fresh role invocations, exact-head check and review evidence,
merge confirmation, blockers, and reported usage for the dashboard.

`bash factory/checks.sh` passed 41 offline tests. The proof tests use mocked
GitHub and Copilot adapters, real temporary Git repositories, actual macOS
filesystem denial probes with synthetic inputs, and a dashboard rendering
check. The legacy baseline required fixing a test lock and making its
subprocesses resolve their repository from the temporary checkout rather than
the product checkout. An initial run attempted a read-only fetch from the
product checkout's configured `origin`; the corrected suite uses local remotes.

Gate B is **blocked**. No live model prompt, sandbox mutation, real PR
validation, Actions run, or merge was performed. The live entry point refuses
to start without attempt-specific approval, and the intended runtime does not
have a dedicated Copilot credential supplied. Local sandbox enforcement is
not proof that the live Copilot process can complete an isolated review.
