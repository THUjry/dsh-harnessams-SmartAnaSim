#!/bin/sh
# run.sh -- example driver: sweep worker + psf parse over a scratch run dir.
# Copy template.scs and sweep_config.json from this folder into a scratch run
# directory, point RUN_DIR at it, then run this script from anywhere:
#   sh run.sh
# Two script trees exist -- do not mix them up:
#   - this folder: example seeds INSIDE the skill (scripts/sweep under the
#     skill's base directory);
#   - the worker and the psf parser: the operational python tree that is a
#     SIBLING of the skill's base directory (../scripts/ resolved against the
#     skill base).

RUN_DIR="."                 # scratch run directory holding template.scs + sweep_config.json
PY=python                   # python interpreter

SELF_DIR=$(cd "$(dirname "$0")" && pwd)
SKILL_BASE=$(cd "$SELF_DIR/../.." && pwd)
WORKER="$SKILL_BASE/../scripts/spectre/spectre_sweep_worker.py"
PARSER="$SKILL_BASE/../scripts/spectre/spectre_psf_parse.py"

set -e
"$PY" "$WORKER" --work-dir "$RUN_DIR"
"$PY" "$PARSER" --work-dir "$RUN_DIR"
