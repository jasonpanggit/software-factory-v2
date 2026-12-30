# Quick task: replay protection on the live nomination path

**Gate A** (maintainer, 2026-12-30): "replay protection on the live path". Local code and offline tests only. No
commit, push, merge, live run or factory model call. Nothing across hosts.

## Problem (observed)

Sandbox comment 8190101995 admitted a job in two live runs, one per runner checkout. Only the per-checkout
"issue already has a job" refusal protects against reuse, so a fresh checkout accepts a used comment (AC-302).

## Design

- New `factory/bin/_nominated_ledger.py`: one permanent entry per `(repository_id, comment_id)` in
  `$HOME/.factory-nomination-ledger/`, owner-only (`0700` directory, `0600` files), written atomically with
  `write_private(replace=False)`. (`~/.software-factory` was the first choice; another tool already uses it.) An
  existing entry, an unsafe directory, a ledger inside the checkout or any write error refuses.
- `job::cmd_create` claims the entry for a grant that has a nomination, after every other refusal check and just
  before the job is published. A refusal is `PreDispatchRefused`; no job is written. Published recovery does not
  run `cmd_create`, so it never claims twice.
- Before the claim, the ledger's parent directories are synced; a failed sync refuses.
- A crash between the claim and publication uses up the comment. A new `/factory run` comment works, after the
  existing intake recovery if the crash left an intent holding capacity.
- The module is pinned in the factory and controller inputs, for nomination runs only.
- Not the Phase 8 store: that needs genesis, claim and retention limits the live path does not configure, and it
  prunes entries. The grant is unchanged (an existing test pins the fields `nominate` adds).

## O-20 (unwired Phase 8 path)

When `cmd_create` refuses after `nomination_gate` admitted and **before `publish` is called** (the pre-publish
checks, `nomination_bind` and the ledger claim), settle that action's record with `reconcile(action=...)`, which
closes it as `closed-unpublished`. Once publication has started the outcome stays uncertain, as today.

## Limits

- Not all of AC-302. A distinct comment refused because a job exists is not used up, and two checkouts can still
  admit two different comments for one issue.
- One user account on one machine. Another `HOME`, user or host has its own ledger, deleting the directory
  forgets it, and the same OS user can edit it.
- No cutover rule: comments used before this change are not in the ledger. The only live runs of this path used
  comment 8190101995 on issue #33, which is closed, and preflight requires an open issue.
- INTAKE-01 stays unmet.

## Verification

Failing tests first: a used comment in a fresh job directory is refused with no job, including after a crash
before publication; an unsafe ledger directory or a failed sync refuses; a changed ledger module refuses; a
refused creation leaves the Phase 8 issue nominable. Then the nomination test modules and the full suite on a
frozen snapshot, and one independent review.
