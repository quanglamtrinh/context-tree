#!/usr/bin/env bash
# Run gates one after another against an exported commit (never the live working tree), one log per gate.
# Model-using gates share the single local inference slot, so nothing here runs in parallel.
# Usage: tests/s15/gates.sh <commit> <outdir> <gate>...
#   gates: unit, launch, or any smoke mode that the commit's tests/run-smoke.sh accepts.
set -uo pipefail
umask 077
root=$(cd "$(dirname "$0")/../.." && pwd -P)
commit=$(git -C "$root" rev-parse --verify "$1^{commit}") || exit 2
out=$2
shift 2
short=${commit:0:10}
src="$root/.smoke-src-$short"
if [[ ! -d $src ]]; then
    mkdir -p "$src"
    git -C "$root" archive "$commit" | tar -x -C "$src"
fi
export CT_LAB_RUNTIME=${CT_LAB_RUNTIME:-"$root/../agent-integration-poc/sandbox/runtime"}
mkdir -p "$out"
out=$(cd "$out" && pwd -P)
for gate in "$@"; do
    log="$out/$gate-$short.log"
    start=$(date +%s)
    printf '%s gate %s at %s\n' "$(date -Is)" "$gate" "$commit" > "$log"
    case $gate in
        unit) (cd "$src" && python3 -B -m unittest discover -s tests) >> "$log" 2>&1 ;;
        launch) CT_LAUNCH_STATE=.smoke-launch-check bash "$src/tests/s1/launch-check.sh" "$out/launch-$short" >> "$log" 2>&1 ;;
        *) bash "$root/tests/s1/smoke-at.sh" "$commit" "$gate" >> "$log" 2>&1 ;;
    esac
    code=$?
    printf '%s exit=%s seconds=%s\n' "$gate" "$code" "$(( $(date +%s) - start ))" | tee -a "$out/summary-$short.txt"
done
