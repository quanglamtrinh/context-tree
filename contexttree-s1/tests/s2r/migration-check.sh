#!/usr/bin/env bash
# Migration rehearsal (S2R): launch the build of <commit> exactly as a person would (bash run.sh, via
# tests/s1/launch-check.sh) on a copy of a complete state written by the application at the starting commit df46f17,
# the way the user's own first launch will migrate their state. The copy is disposable; the source is not touched.
# Checks: an identical backup is written before migration; project.json becomes schema 5 with additions only (the
# S2 consent is recorded as consent for "discovery-1", which no longer counts); the provider configuration keeps
# everything but ContextTree's own changing entries; and the window appears.
# Usage: tests/s2r/migration-check.sh <commit> <state written by df46f17> <outdir>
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
cp "$state/project.json" "$out/project-after.json"
python3 - "$state" "$out" <<'PY'
import hashlib, json, sys
from pathlib import Path
state, out = Path(sys.argv[1]), Path(sys.argv[2])
before = json.loads((out / "project-before.json").read_text())
backups = sorted(state.glob("project.json.schema4-backup-*"))
assert len(backups) == 1, backups
assert hashlib.sha256(backups[0].read_bytes()).hexdigest() == (out / "before.sha256").read_text().strip()
assert oct(backups[0].stat().st_mode & 0o777) == "0o600"
after = json.loads((state / "project.json").read_text())


def contains(new, old):
    if isinstance(old, dict):
        return isinstance(new, dict) and all(k in new and contains(new[k], v) for k, v in old.items())
    if isinstance(old, list):
        return isinstance(new, list) and len(new) == len(old) and all(contains(n, o) for n, o in zip(new, old))
    return new == old


assert (before["schema"], after["schema"]) == (4, 5)
assert set(after) - set(before) == {"consent_version", "guidance_since"}
for key in set(before) - {"schema"}:
    assert contains(after[key], before[key]), key
assert after["consent_version"] == ("discovery-1" if before["discovery_consent"] else None)
for key, row in before["nodes"].items():
    assert set(after["nodes"][key]) - set(row) == {"guidance_copied", "guidance_left_out"}, key
for row in after["applied"]:
    assert row["in_effect"] == row["applied"] and row["source"] == "signal" and not row["provisional"]
config_before = (out / "config-before.toml").read_text().splitlines()
config_after = (out / "config-after.toml").read_text().splitlines()
changed = [(a, b) for a, b in zip(config_before, config_after) if a != b]
assert all(a.startswith("base_url = ") and b.startswith("base_url = ") for a, b in changed), changed
assert len(config_after) == len(config_before), "the provider configuration lost or gained entries"
summary = {"backup": backups[0].name, "backup_identical": True, "schema": [4, 5], "nodes": len(after["nodes"]),
           "earlier_content_unchanged": True, "added": sorted(set(after) - set(before)),
           "consent_before": before["discovery_consent"], "consent_version_after": after["consent_version"],
           "applied_states": len(after["applied"]), "task_records": len(after["task_suggestions"]),
           "saved_tasks": len(after["backlog"]), "operations": len(after["operations"]),
           "provider_config_changed_lines": len(changed)}
(out / "migration-check.json").write_text(json.dumps(summary, indent=1))
print(json.dumps(summary))
PY
tail -1 "$out/launch.log"
