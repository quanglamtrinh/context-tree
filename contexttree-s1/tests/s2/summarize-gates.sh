#!/usr/bin/env bash
# Summarize one run of tests/s15/gates.sh for the committed evidence: exits and durations, the unit result, the
# smoke-pass lines, and each smoke's JSON event lines (the raw logs stay in the ignored evidence/s2/raw/).
# Usage: tests/s2/summarize-gates.sh <raw dir> <commit> <outdir> <title line>
set -euo pipefail
raw=$1
short=$(git -C "$(dirname "$0")/../.." rev-parse --short=10 "$2")
out=$3
title=$4
mkdir -p "$out"
summary="$out/gates-$short.txt"
{
    printf '# %s\n' "$title"
    printf 'Run sequentially with tests/s15/gates.sh (git archive export, tests/s1/smoke-at.sh, xvfb-run -a, disposable state) and tests/s1/launch-check.sh. Raw logs: %s (not committed).\n\n' "$raw"
    printf '## exits and durations\n'
    sed 's/^/    /' "$raw/summary-$short.txt"
    for log in "$raw"/*-"$short".log; do
        gate=$(basename "$log" "-$short.log")
        printf '\n## %s\n' "$gate"
        if [[ $gate == unit ]]; then
            grep -E '^(Ran [0-9]+ tests|OK|FAILED)' "$log" | sed 's/^/    /'
        elif [[ $gate == launch ]]; then
            grep -E 'Launch check passed|No ContextTree window|exited with' "$log" | sed 's/^/    /' || true
        else
            grep -E '"event": "smoke-pass"' "$log" | sed 's/^/    /' || printf '    (no smoke-pass line)\n'
            grep -E '^\{"' "$log" > "$out/$gate-events-$short.txt" || true
        fi
    done
} > "$summary"
printf 'Summary written to %s\n' "$summary"
