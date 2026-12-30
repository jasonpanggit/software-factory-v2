"""One permanent entry for each /factory run comment that has admitted a job, outside every checkout.

A comment is claimed once per user account and HOME. Nothing here expires or removes an entry, and nothing
here creates the ledger: `job state-setup` does, and a claim needs the whole safety state to agree with it.
It does not protect against the same OS user, another HOME, another user or another host.
"""

import json
import os
from pathlib import Path

from _safety_state import LEDGER, StateError, locked, read_record, require_newer, require_state
from _validation_state import ValidationError, open_directory, require, write_private


def claim(root, block, run_id, job_id, *, verify_genesis):
    """Record that this comment admitted job_id; refuse if any job was admitted with it before."""
    used = False
    try:
        read_record()  # before the lock file is created, so that a claim on absent state writes nothing
        with locked(exclusive=False):
            record = require_state(root, block["repository_id"], verify_genesis=verify_genesis)
            require_newer(record, block["created_at"])
            directory = Path.home().resolve(strict=True) / LEDGER
            # An entry is durable only if the directory's own name is, and so is the existence record's.
            with open_directory(directory.parent) as handle:
                os.fsync(handle)
            content = (json.dumps({"version": 1, "repository_id": block["repository_id"],
                                   "comment_id": block["comment_id"], "issue": block["issue"],
                                   "run_id": run_id, "job": job_id, "checkout": str(root),
                                   "state": record["genesis_id"]}) + "\n").encode()
            with open_directory(directory) as handle:
                metadata = os.fstat(handle)
                require(metadata.st_uid == os.getuid() and metadata.st_mode & 0o077 == 0,
                        "ledger is not owner-only")
                try:
                    write_private(handle, f"c-{block['repository_id']}-{block['comment_id']}.json", content,
                                  replace=False)
                except FileExistsError:
                    used = True
    except (StateError, OSError, ValidationError):
        raise ValidationError("nomination ledger is unavailable; this comment may now be used up") from None
    require(not used, "nomination comment was already used; post a new /factory run comment")
