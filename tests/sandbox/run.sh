#!/usr/bin/env bash
# Run the sandbox against a real HA core. Linux / WSL only.
#   tests/sandbox/run.sh            # all sandbox tests
#   tests/sandbox/run.sh -k test_10 # pass extra pytest args
# VENV defaults to ~/venvs/tempur-sbx (see README.md for how to build it).
set -euo pipefail
cd "$(dirname "$0")/../.."
VENV="${VENV:-$HOME/venvs/tempur-sbx}"
PYTHONPATH=. "$VENV/bin/python" -m pytest -c tests/sandbox/pytest.ini \
  --rootdir tests/sandbox tests/sandbox -q -s -p no:logging -W ignore "$@"
