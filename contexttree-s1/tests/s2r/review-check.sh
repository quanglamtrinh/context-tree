#!/usr/bin/env bash
# Check 5 of handoff S2R Section 10.2: a provider profile whose hooks were trusted at the starting commit's hook
# commands still shows the status active under the build of <commit>, and no review screen appears. The build runs on
# a disposable copy of a complete state written at the starting commit (the source is not touched), on a private
# Xvfb display, through the same smoke harness as tests/run-smoke.sh (mode --smoke-s2r-review). The copy is also
# migrated from schema 4 on the way, with its backup written first.
# Usage: tests/s2r/review-check.sh <commit> <state written by df46f17, hooks trusted> <outdir>
set -euo pipefail
umask 077
root=$(cd "$(dirname "$0")/../.." && pwd -P)
commit=$(git -C "$root" rev-parse --verify "$1^{commit}")
source_state=$(cd "$2" && pwd -P)
out=$3
mkdir -p "$out"
out=$(cd "$out" && pwd -P)
short=${commit:0:10}
src="$root/.smoke-src-$short"
if [[ ! -d $src ]]; then
    mkdir -p "$src"
    git -C "$root" archive "$commit" | tar -x -C "$src"
fi
export CT_LAB_RUNTIME=${CT_LAB_RUNTIME:-"$root/../agent-integration-poc/sandbox/runtime"}
name=".smoke-review-$(date +%H%M%S)"
state="$src/$name"
cp -a "$source_state" "$state"
chmod 700 "$state"
rm -f "$state"/*.png
grep -c trusted_hash "$state/provider/codex/config.toml" > "$out/trust-records-before.txt" || true
sha256sum "$state/provider/codex/hooks.json" > "$out/hooks-before.sha256"
export CT_STATE_NAME="$name" LIBGL_ALWAYS_SOFTWARE=1
export __EGL_VENDOR_LIBRARY_FILENAMES=/usr/share/glvnd/egl_vendor.d/50_mesa.json
cd "$src"
set +e
xvfb-run -a -s '-screen 0 1700x1060x24 -extension GLX -nolisten tcp' bash -c '
    export CT_OWNED_TEST_DISPLAY="$DISPLAY"
    timeout -k 6s 900s bash run.sh --smoke-s2r-review
' > "$out/review.log" 2>&1
code=$?
set -e
grep -c trusted_hash "$state/provider/codex/config.toml" > "$out/trust-records-after.txt" || true
sha256sum "$state/provider/codex/hooks.json" > "$out/hooks-after.sha256"
ls "$state" | grep -E '^project\.json\.schema4-backup-' > "$out/backup.txt" || true
cp "$state"/*.png "$out/" 2>/dev/null || true
printf 'state %s exit %s\n' "$name" "$code" | tee "$out/result.txt"
exit "$code"
