#!/usr/bin/env bash
# S1.5 outcome record (handoff Section 9.3): Build prompt and Suggest fields, five runs each on the two reference
# inputs of Appendix A, on the pinned runtime with the code and probe of an exported commit, in a disposable state,
# without a display. Runs one job at a time. Copies runs.json (raw model text, result, timing, tokens) to OUTDIR.
# Usage: tests/s15/quality.sh <commit> <outdir> [count]
set -euo pipefail
umask 077
root=$(cd "$(dirname "$0")/../.." && pwd -P)
commit=$(git -C "$root" rev-parse --verify "$1^{commit}")
out=$2
count=${3:-5}
short=${commit:0:10}
src="$root/.smoke-src-$short"
if [[ ! -d $src ]]; then
    mkdir -p "$src"
    git -C "$root" archive "$commit" | tar -x -C "$src"
fi
export CT_LAB_RUNTIME=${CT_LAB_RUNTIME:-"$root/../agent-integration-poc/sandbox/runtime"}
state=".smoke-quality-$(date +%H%M%S)"
bash "$src/tests/s15/ns-run.sh" "$src" "$state" jobs_probe.py \
    build a1 "$count" build a2 "$count" suggest a1 "$count" suggest a2 "$count"
mkdir -p "$out"
cp "$src/$state/probe/runs.json" "$out/runs-$short.json"
printf 'Outcome record written to %s/runs-%s.json (state %s)\n' "$out" "$short" "$src/$state"
