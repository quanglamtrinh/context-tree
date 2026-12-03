#!/usr/bin/env bash
# Run one smoke mode against an exported snapshot of a commit, so edits in the working tree cannot leak into a
# running test and every result names the commit it tested. The snapshot is extracted once into the working
# copy's ignored .smoke-src-<commit>/ directory; its own disposable .smoke-validation-* state lives inside it.
# Usage: tests/s1/smoke-at.sh <commit> <native|full|composer|s1|wp6>
set -euo pipefail
root=$(cd "$(dirname "$0")/../.." && pwd -P)
commit=$(git -C "$root" rev-parse --verify "$1^{commit}")
mode=$2
src="$root/.smoke-src-${commit:0:10}"
if [[ ! -d $src ]]; then
    mkdir -p "$src"
    git -C "$root" archive "$commit" | tar -x -C "$src"
fi
export CT_LAB_RUNTIME=${CT_LAB_RUNTIME:-"$root/../agent-integration-poc/sandbox/runtime"}
printf 'Smoke at commit %s, mode %s\n' "$commit" "$mode" >&2
exec bash "$src/tests/run-smoke.sh" "$mode"
