#!/usr/bin/env bash
# Migration rehearsal (S1.5): launch the build of <commit> exactly as a person would (bash run.sh, via
# tests/s1/launch-check.sh) on a copy of a complete state written by the application at the starting commit 08730d4,
# the way the user's own first launch will migrate their state. The copy is disposable; the source is not touched.
# Checks: an identical backup is written before migration, project.json becomes schema 3 with the same nodes,
# fields, receipts and saved tasks, earlier prepared prompts are kept but not copyable, and the window appears.
# Usage: tests/s15/migration-check.sh <commit> <state written by 08730d4> <outdir>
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
name=".smoke-migration-$(date +%H%M%S)"
state="$src/$name"
cp -a "$source_state" "$state"
chmod 700 "$state"
rm -f "$state"/*.png
sha256sum "$state/project.json" | cut -d' ' -f1 > "$out/before.sha256"
cp "$state/project.json" "$out/project-before.json"
CT_LAUNCH_STATE=$name CT_LAUNCH_FRESH=0 bash "$src/tests/s1/launch-check.sh" "$out/launch" > "$out/launch.log" 2>&1
python3 - "$state" "$out" <<'PY'
import hashlib, json, sys
from pathlib import Path
state, out = Path(sys.argv[1]), Path(sys.argv[2])
before = json.loads((out / "project-before.json").read_text())
backups = sorted(state.glob("project.json.schema2-backup-*"))
assert len(backups) == 1, backups
assert hashlib.sha256(backups[0].read_bytes()).hexdigest() == (out / "before.sha256").read_text().strip()
assert oct(backups[0].stat().st_mode & 0o777) == "0o600"
after = json.loads((state / "project.json").read_text())
assert (before["schema"], after["schema"]) == (2, 3)
assert set(after["nodes"]) == set(before["nodes"])
for key, row in before["nodes"].items():
    new = after["nodes"][key]
    assert [(f["name"], f["value"], f["enabled"]) for f in new["fields"]] == \
        [(f["name"], f["value"], f["enabled"]) for f in row["fields"]], key
    assert [r["text"] for r in new["receipts"]] == [r["text"] for r in row["receipts"]], key
    assert all(r["kind"] == "legacy" for r in new["receipts"]), key
    assert new["revision"] == (len(row["receipts"]) - 1 if row["receipts"] else None), key
assert len(after["backlog"]) == len(before["backlog"]) and len(after["operations"]) == len(before["operations"])
summary = {"backup": backups[0].name, "backup_identical": True, "schema": [2, 3], "nodes": len(after["nodes"]),
           "receipts_kept_as_legacy": sum(len(r["receipts"]) for r in after["nodes"].values()),
           "fields_unchanged": True, "saved_tasks": len(after["backlog"]), "operations": len(after["operations"])}
(out / "migration-check.json").write_text(json.dumps(summary, indent=1))
print(json.dumps(summary))
PY
cat "$out/launch.log" | tail -1
