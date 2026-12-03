#!/usr/bin/env bash
# Rehearse the proposed integration of the S1 branch into the original prototype, in a disposable clone that
# reproduces the original's dirty state. The original is only read (clone with --no-local, copies of its
# uncommitted files, read-only git status/diff); its .lab-state is never read.
# Usage: bash tests/s1/rehearse-integration.sh SNAPSHOT [OUTDIR]
set -euo pipefail
umask 077
root=$(cd "$(dirname "$0")/../.." && pwd -P)
original=$(cd "$root/../contexttree-prototype" && pwd -P)
snapshot=$1
out=${2:-"$root/evidence/s1/raw/rehearsal"}
clone="$root/.smoke-rehearsal"
if [[ -e $clone ]]; then rm -rf -- "${clone:?}"; fi
mkdir -p "$out"
step() { printf '\n## %s\n' "$*"; }
{
step "0. Disposable clone of the original, reproducing its uncommitted work"
GIT_OPTIONAL_LOCKS=0 git clone -q --no-local --branch experiment/native-composable-workspace "$original" "$clone"
git -C "$clone" remote remove origin
git -C "$original" --no-optional-locks status --porcelain=v1 --untracked-files=all > "$out/original-status.txt"
python3 - "$original" "$clone" "$out/original-status.txt" <<'PY'
import shutil, sys
original, clone, status = sys.argv[1:4]
for line in open(status, encoding="utf-8"):
    flag, path = line[:2], line[3:].rstrip("\n")
    if flag not in (" M", "??"):
        raise SystemExit(f"unexpected status {flag!r} for {path}")
    shutil.copy2(f"{original}/{path}", f"{clone}/{path}")
PY
for repo in "$original" "$clone"; do
    printf '%s diff-HEAD sha256 %s\n' "$repo" "$(git -C "$repo" --no-optional-locks diff HEAD | sha256sum | cut -d' ' -f1)"
done
diff <(git -C "$original" --no-optional-locks status --porcelain=v1 --untracked-files=all) \
     <(git -C "$clone" --no-optional-locks status --porcelain=v1 --untracked-files=all) && echo "status identical"

step "0b. A genuine schema 1 state written by the clone's pre-S1 code (synthetic; not the original's .lab-state)"
mkdir -m 700 "$clone/.smoke-migrate"
(cd "$clone" && python3 -B - <<'PY'
from pathlib import Path
from contexttree.project import Project, new_id, save
project = Project(name="Rehearsal project")
node = project.create("Rehearsal root", task="Synthetic task written by the pre-S1 code.")
project.bind(node, new_id())
save(Path(".smoke-migrate/project.json"), project)
print("schema 1 state written:", Path(".smoke-migrate/project.json").read_text().count('"schema": 1'), "marker")
PY
)
sha256sum "$clone/.smoke-migrate/project.json" | cut -d' ' -f1 > "$out/schema1-sha256.txt"

step "1. Fetch the S1 branch from the working copy as a local branch (no remote is added)"
git -C "$clone" fetch -q "$root" implementation:s1/implementation
git -C "$clone" log --oneline -n 1 s1/implementation

step "2. Read-only check: the uncommitted work equals the snapshot commit"
bash "$root/tests/s1/verify-snapshot.sh" "$clone" "$snapshot"

step "3. Stage the uncommitted work (proven identical to the snapshot), then switch to the S1 branch"
git -C "$clone" add -A
git -C "$clone" switch --discard-changes s1/implementation
git -C "$clone" status --short --branch --untracked-files=all
test "$(git -C "$clone" rev-parse HEAD)" = "$(git -C "$root" rev-parse implementation)" && echo "HEAD equals the S1 tip"
test -z "$(git -C "$clone" status --porcelain --untracked-files=normal)" && echo "working tree clean (ignored state kept)"
cmp -s <(sha256sum < "$clone/.smoke-migrate/project.json" | cut -d' ' -f1) "$out/schema1-sha256.txt" && \
    echo "ignored state untouched by the switch"
} 2>&1 | tee "$out/rehearsal.txt"
