"""One permanent entry for each /factory run comment that has admitted a job, outside every checkout.

A comment is claimed once per user account and HOME. Nothing here expires or removes an entry. It does not
protect against the same OS user, another HOME, another user or another host.
"""

import json
import os
from pathlib import Path

from _validation_state import ValidationError, open_directory, require, write_private

LEDGER = ".factory-nomination-ledger"  # directly under HOME, apart from any other tool's data


def claim(root, block, run_id, job_id):
    """Record that this comment admitted job_id; refuse if any job was admitted with it before."""
    used = False
    try:
        directory = Path.home().resolve(strict=True) / LEDGER
        require(not directory.resolve().is_relative_to(Path(root).resolve()), "ledger is inside the checkout")
        directory.mkdir(mode=0o700, exist_ok=True)
        # An entry is durable only if the directory's own name is.
        with open_directory(directory.parent) as handle:
            os.fsync(handle)
        content = (json.dumps({"version": 1, "repository_id": block["repository_id"],
                               "comment_id": block["comment_id"], "issue": block["issue"],
                               "run_id": run_id, "job": job_id, "checkout": str(root)}) + "\n").encode()
        with open_directory(directory) as handle:
            metadata = os.fstat(handle)
            require(metadata.st_uid == os.getuid() and metadata.st_mode & 0o077 == 0, "ledger is not owner-only")
            try:
                write_private(handle, f"c-{block['repository_id']}-{block['comment_id']}.json", content,
                              replace=False)
            except FileExistsError:
                used = True
    except (OSError, ValidationError):
        raise ValidationError("nomination ledger is unavailable; this comment may now be used up") from None
    require(not used, "nomination comment was already used; post a new /factory run comment")
