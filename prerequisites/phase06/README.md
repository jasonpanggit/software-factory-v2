# Phase 06 Linux publisher calibration

This package is for one supervised, zero-model, no-merge calibration against
the public `jasonpanggit/software-factory-v2-sandbox@main`. It does not install
or start a service, change the v1 path, or confer authority to use credentials,
make provider calls, or run T005/T006.

## Offline verification

From the repository root:

```sh
python3 -I -S -B -m unittest discover -s prerequisites/phase06 -p test_calibration.py
```

The suite uses fabricated records, a simulated provider, independent Git object
vectors, and the same v1 persistence helpers the calibration uses. Its temporary
admission directories are created beside the tests, so use a checkout without
group- or world-writable ancestors. It does not call GitHub, run candidate code
or verify Linux accounts, ACLs or GitHub behavior.

## Commands and boundaries

Use a trusted, pinned checkout of `prerequisites/phase06/` and the three v1
dependency files in `factory/bin/` (`_validation_state.py`, `_config.py`,
`_proof.py`). Run commands as `python3 -I -S -B <script> <command>`. All commands
require `--manifest` and `--approval-digest`. The digest is the SHA-256 of
canonical decoded JSON as defined by v1's `_proof.evidence_digest`. It binds the
inputs; it is **not** an authorization or a signature. An independently
authorized setup must deliver the approved digest and protect the manifest,
code, state and credentials. Never derive an execution grant from a manifest.

| Script and command | Effect |
| --- | --- |
| `publisher.py prepare` | Creates an exclusive local claim and journal, and publishes its sanitized projection; no network or credentials. |
| `publisher.py publish` | Requires a prepared journal and claims the fixed calibration slot before contacting GitHub. Uses only the file explicitly named by `--credential-file`, and only after anonymous target/candidate preflight. |
| `publisher.py reconcile` | Once per interrupted attempt, reads the provider anonymously and may record exact positive readback in the publisher's journal. Never opens a credential or re-arms publication. Missing evidence stays `EFFECT_UNKNOWN`. |
| `collector.py observe` | Reads only the sealed manifest, sanitized projection and public provider metadata. An optional `--cached-projection` expects the prior projection's `cache` object; this is presentation data, not provider evidence. |

The approved manifest binds the public repository and numeric IDs, base and
workflow, single candidate path and old/new blob IDs, base64-encoded
replacement, reviewed dependency closure, expected tree and exact unsigned
commit, fixed attempt and branch, expiry, read budget, and two absolute
nonoverlapping directories. Before real use the operator must independently
review the complete check dependency closure and pin a harmless `100644`
file replacement outside it. The code verifies the declared dependencies and
the complete tree, not the completeness of the review. It refuses tree
truncation, paths outside the supported character/depth limits, links or
executable modes at the replacement path, wrong object identity and marker
presence. If GitHub serializes a different commit, it must not create a ref.

The state directory belongs to the dedicated publisher, mode `0700`, with a
stable identity and no competing writers, restore or replacement route for the
duration of the attempt. The separate projection directory belongs to that
publisher, has group read/traverse only (mode `0750` or `2750`), and contains
a `0640` projection assigned to the directory's designated observer group.
The publisher must be allowed to assign that group.
Parent directories and the deployed code must be trusted. Establish these
permissions and credential delivery on the actual Linux runner before any
authorized live setup. The collector account must have no journal access,
write permissions, or publisher credential. The publisher has no model
credential and must not execute worker or candidate code. CLI receipt
validation, a file lock and a one-use local slot do not fence independent
factory or administrator routes; exclude those separately.

The adapter sends at most five write requests, and confirms each against a
separate anonymous read before advancing. Limit envelopes to 256 KiB per
response, 512 tree entries, 8 path levels, 15-24 publish reads, 2 reconciliation
reads and 10 observation reads. Every command, including observation and
reconciliation, is gated by the same expiry. Each request has a supervised
ceiling of seven seconds, further limited by expiry. There is no retry, redirect,
pagination or ambient authentication. An `UNKNOWN` can reflect a request
that took effect; it never implies the branch or PR can be removed. Positive
reconciliation does not identify who created a content-addressed object.
The adapter has no PR update, close, delete, force-push, rerun or merge path.
A separately authorized live calibration must bind containment and cleanup
before it starts, including objects left by a stopped attempt.
The setup must address possible GitHub commit serialization differences
(including the message's final newline). The offline test vectors establish
the expected Git identities, not the format GitHub will store or return.

The supported `publish` command chooses its slot from trusted code, never
from arguments, environment or the manifest. Separately authorized setup
must provide an empty publisher-owned directory at
`/var/lib/factory-phase06/calibration-admission`, mode `0700`, with trusted,
non-group/world-writable ancestors. It must not overlap the publisher
journal or projection. No command creates or resets the slot.

While holding the prepared journal's lock, the command commits an exclusive
`started.json` record with v1's private, create-only file writer. The record
binds the attempt, manifest digest, repository ID, base and head. Even a
preflight failure can spend the slot; it does not imply any effect was sent.
After the publisher returns, the command releases that lock and checks the
exact reservation with `confirm_draft_handoff`. The helper re-locks and reads
the private journal without writing or contacting GitHub. It rejects missing,
expired, mismatched or reconciled evidence and never accepts the projection.
Only the original invocation can write `confirmed.json`, binding the start
record's digest and exact draft number, before reporting success.

The two records are create-only through the command; they do not protect
against another process with the publisher identity or a storage rollback.
An interrupted call or an unconfirmed write does not return success even if
files or a draft exist. An occupied slot refuses new manifests as well as
replays; `prepare` and `reconcile` cannot release it. Stdout and projection
are not confirmation evidence. A failed projection write still stops the
command, even if the journal has reached `DONE`. There is no recovery reader,
cross-host fence or v1 lifecycle change. Before live use, independently
exclude any other way to invoke the effect code, acquire the credential or
replace the slot.

A projection heartbeat denotes the last publisher progress record; it does
not prove an active process. Source refresh and heartbeat are separate
clocks, and stale or unavailable data does not imply failure or completion.
The observer can report `ATTACHMENT_CONFIRMED` for the exact draft and native
first-attempt required check. It still reports `EXECUTION_UNVERIFIED`: public
attachment evidence cannot independently prove the workflow revision Actions
selected and the revision the check tested. Do not count it as complete
calibration. Workflow maintenance and protected revert, independent execution
provenance, Linux isolation, and the shared controller and distinct hosted
lifecycle remain separate prerequisites. Phase 06 readiness is unchanged.
