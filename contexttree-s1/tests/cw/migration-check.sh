#!/usr/bin/env bash
# Migration rehearsal (CW Section 8.2, native check 4). A state written at the starting commit 4092576: the schema-5
# project.json that the starting commit's code wrote (tests/fixtures/schema5-cw-4092576.json: node fields, prompt fields,
# pending suggestions, selected context and receipts), opened once by the starting commit's own launcher so that it
# holds everything a person's state holds. A copy of it is then launched with the build of <commit> exactly as a person
# would (bash run.sh, via tests/s1/launch-check.sh). Disposable copies only; nothing else is touched.
# Checks: an identical backup is written before migration; project.json becomes schema 7 with the Objective rename and CW additions (every
# field, description, suggestion, selection and receipt kept; receipts kept as snapshots without inputs); the provider
# configuration keeps everything but ContextTree's own changing entries; the window appears.
# Usage: tests/cw/migration-check.sh <commit> <outdir>
set -euo pipefail
umask 077
root=$(cd "$(dirname "$0")/../.." && pwd -P)
commit=$(git -C "$root" rev-parse --verify "$1^{commit}")
start=40925769939e3c5db0caa4382c4f79b558d0f081
out=$2
mkdir -p "$out"
out=$(cd "$out" && pwd -P)
export CT_LAB_RUNTIME=${CT_LAB_RUNTIME:-"$root/../agent-integration-poc/sandbox/runtime"}

exported() {
    local src="$root/.smoke-src-${1:0:10}"
    if [[ ! -d $src ]]; then
        mkdir -p "$src"
        git -C "$root" archive "$1" | tar -x -C "$src"
    fi
    printf '%s\n' "$src"
}
old=$(exported "$start")
new=$(exported "$commit")
name=".smoke-cw-migration-$(date +%H%M%S)"

mkdir -m 700 "$old/$name"
cp "$root/tests/fixtures/schema5-cw-4092576.json" "$old/$name/project.json"
CT_LAUNCH_STATE=$name CT_LAUNCH_FRESH=0 bash "$old/tests/s1/launch-check.sh" "$out/launch-start" \
    > "$out/launch-start.log" 2>&1
[[ ! -e $new/$name ]] || { echo "The state copy already exists." >&2; exit 2; }
cp -a "$old/$name" "$new/$name"
chmod 700 "$new/$name"
rm -f "$new/$name"/*.png
state="$new/$name"
sha256sum "$state/project.json" | cut -d' ' -f1 > "$out/before.sha256"
cp "$state/project.json" "$out/project-before.json"
cp "$state/provider/codex/config.toml" "$out/config-before.toml"
CT_LAUNCH_STATE=$name CT_LAUNCH_FRESH=0 bash "$new/tests/s1/launch-check.sh" "$out/launch" > "$out/launch.log" 2>&1
cp "$state/provider/codex/config.toml" "$out/config-after.toml"
cp "$state/project.json" "$out/project-after.json"
python3 - "$state" "$out" <<'PY'
import hashlib, json, sys
from pathlib import Path
state, out = Path(sys.argv[1]), Path(sys.argv[2])
before = json.loads((out / "project-before.json").read_text())
backups = sorted(state.glob("project.json.schema5-backup-*"))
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


assert (before["schema"], after["schema"]) == (5, 7)
for row in before["nodes"].values():
    row["objective"] = row.pop("task")
assert set(after) == set(before)
for key in set(before) - {"schema"}:
    assert contains(after[key], before[key]), key
for key, row in before["nodes"].items():
    new = after["nodes"][key]
    assert set(new) - set(row) == {"intent"} and new["intent"] == "", key
    for old, receipt in zip(row["receipts"], new["receipts"]):
        assert set(receipt) - set(old) == {"copied_at", "snapshot"}, key
        assert (receipt["copied_at"], receipt["snapshot"]) == (None, {"earlier": True}), key
config_before = (out / "config-before.toml").read_text().splitlines()
config_after = (out / "config-after.toml").read_text().splitlines()
changed = [(a, b) for a, b in zip(config_before, config_after) if a != b]
assert all(a.startswith("base_url = ") and b.startswith("base_url = ") for a, b in changed), changed
assert len(config_after) == len(config_before), "the provider configuration lost or gained entries"
nodes = after["nodes"].values()
summary = {"backup": backups[0].name, "backup_identical": True, "backup_mode": "0600", "schema": [5, 7],
           "earlier_content_unchanged": True, "added_to_nodes": ["intent"],
           "added_to_receipts": ["copied_at", "snapshot"], "nodes": len(after["nodes"]),
           "project_fields": len(after["fields"]), "node_fields": sum(len(n["fields"]) for n in nodes),
           "prompt_fields": sum(len(n["prompt_fields"]) for n in nodes),
           "pending_suggestions": sum(len(n["suggestions"]) for n in nodes),
           "selected_context": sum(len(n["context"]) for n in nodes),
           "selected_updates": sum(len(n["update_context"]) for n in nodes),
           "receipts": sum(len(n["receipts"]) for n in nodes),
           "provider_config_changed_lines": len(changed)}
(out / "migration-check.json").write_text(json.dumps(summary, indent=1))
print(json.dumps(summary))
PY
tail -1 "$out/launch.log"
