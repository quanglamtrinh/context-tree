#!/usr/bin/env bash
# Migration rehearsal (S2): launch the build of <commit> exactly as a person would (bash run.sh, via
# tests/s1/launch-check.sh) on a copy of a complete state written by the application at the starting commit b369bd4,
# the way the user's own first launch will migrate their state. The copy is disposable; the source is not touched.
# Checks: an identical backup is written before migration, project.json becomes schema 4 with only additions
# (discovery off, no consent, no applied states, suggestions or updates), the provider configuration keeps
# everything but ContextTree's own changing entries, and the window appears.
# Usage: tests/s2/migration-check.sh <commit> <state written by b369bd4> <outdir>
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
cp "$state/provider/codex/config.toml" "$out/config-before.toml"
CT_LAUNCH_STATE=$name CT_LAUNCH_FRESH=0 bash "$src/tests/s1/launch-check.sh" "$out/launch" > "$out/launch.log" 2>&1
cp "$state/provider/codex/config.toml" "$out/config-after.toml"
python3 - "$state" "$out" <<'PY'
import hashlib, json, sys
from pathlib import Path
state, out = Path(sys.argv[1]), Path(sys.argv[2])
before = json.loads((out / "project-before.json").read_text())
backups = sorted(state.glob("project.json.schema3-backup-*"))
assert len(backups) == 1, backups
assert hashlib.sha256(backups[0].read_bytes()).hexdigest() == (out / "before.sha256").read_text().strip()
assert oct(backups[0].stat().st_mode & 0o777) == "0o600"
after = json.loads((state / "project.json").read_text())
assert (before["schema"], after["schema"]) == (3, 4)
assert set(after) - set(before) == {"discovery_consent", "applied", "task_suggestions", "compactions", "updates"}
assert (after["discovery_consent"], after["applied"], after["task_suggestions"], after["updates"]) == (False, [], [], [])
assert set(after["nodes"]) == set(before["nodes"])
for key, row in before["nodes"].items():
    new = after["nodes"][key]
    assert {k: new[k] for k in row} == row, key
    assert (new["discovery"], new["discovery_epoch"], new["update_context"]) == (False, 0, []), key
for name in ("backlog", "operations"):
    assert len(after[name]) == len(before[name])
    for old, new in zip(before[name], after[name]):
        assert {k: new[k] for k in old} == old
config_before = (out / "config-before.toml").read_text().splitlines()
config_after = (out / "config-after.toml").read_text().splitlines()
changed = [(a, b) for a, b in zip(config_before, config_after) if a != b]
assert all(a.startswith("base_url = ") and b.startswith("base_url = ") for a, b in changed), changed
assert len(config_after) == len(config_before), "the provider configuration lost or gained entries"
summary = {"backup": backups[0].name, "backup_identical": True, "schema": [3, 4], "nodes": len(after["nodes"]),
           "node_fields_unchanged": True, "discovery": "off, no consent", "saved_tasks": len(after["backlog"]),
           "operations": len(after["operations"]), "provider_config_changed_lines": len(changed)}
(out / "migration-check.json").write_text(json.dumps(summary, indent=1))
print(json.dumps(summary))
PY
tail -1 "$out/launch.log"
