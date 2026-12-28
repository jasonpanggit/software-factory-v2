#!/usr/bin/env bash
set -euo pipefail

if [[ -n "${FACTORY_PYTHON:-}" ]]; then
  candidates=("$FACTORY_PYTHON")
else
  candidates=(python3 python3.14 python3.13 python3.12 python3.11 python3.10)
fi

for candidate in "${candidates[@]}"; do
  if command -v "$candidate" >/dev/null 2>&1 &&
     "$candidate" -c 'import sys; sys.exit(sys.version_info < (3, 10))' >/dev/null 2>&1; then
    exec "$candidate" "$@"
  fi
done
echo "factory-python: Python 3.10 or later is required" >&2
exit 1
