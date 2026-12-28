# Origin and modification notice

This is a modified version of **Software Factory for Claude Code (v2)**,
created by **ZazenCodes / zazencodes** and distributed under GNU GPL version 3.

Source repository: https://github.com/zazencodes/zazencodes-season-3

Source directory: `src/software-factory-claude-code-v2`

Pinned revision: `8ad763c0d3a24b1341530c8269a8acafa0025f09`

Modified on **2026-12-21** for GitHub Copilot CLI and local Copilot App
repository sessions. This derivative is not the upstream author's original
Claude Code version or an endorsement by that author.

Adapted upstream files: factory/bin/job, gate, route, factory/dashboard.html,
the factory skill, and the eight intake/spec/builder/reviewer/approver profiles
now under .github/agents/. Changes include Copilot schemas/model routing,
removal of Claude hooks/transcript cost parsing, human merge defaults,
commit-bound evidence and protection of factory trust files.

The shared config validator, doctor, dispatcher, orchestrator profile, tests,
configuration, checks and port documentation were added or rewritten for this
port. They are distributed under the same GPLv3 terms.

The upstream LICENSE is included verbatim. Preserve LICENSE and this notice
when conveying this derivative. No commercial or proprietary relicensing
permission is granted here.
