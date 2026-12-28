#!/usr/bin/env bash
# Checks for this toolkit. When installing into another project, replace these
# with that project's actual checks; do not use the toolkit tests as its gate.
set -euo pipefail
PYTHONDONTWRITEBYTECODE=1 "${FACTORY_PYTHON:-python3}" -m unittest discover -s tests -v
