#!/usr/bin/env bash
# Read-only check before integration: prove that the working tree of REPO holds exactly the content of SNAPSHOT
# (every tracked and untracked, non-ignored file), so switching REPO to a branch that contains SNAPSHOT loses
# nothing. Uses --no-optional-locks; writes nothing to REPO.
# Usage: tests/s1/verify-snapshot.sh REPO SNAPSHOT
set -euo pipefail
repo=$1
snapshot=$2
git -C "$repo" --no-optional-locks cat-file -e "$snapshot^{commit}"
python3 - "$repo" "$snapshot" <<'PY'
import subprocess, sys
repo, snapshot = sys.argv[1], sys.argv[2]
def git(*args):
    return subprocess.run(["git", "-C", repo, "--no-optional-locks", *args], check=True, capture_output=True,
                          text=True).stdout
expected = {}
for line in git("ls-tree", "-r", "--full-tree", snapshot).splitlines():
    meta, path = line.split("\t", 1)
    expected[path] = meta.split()[2]
present = set(git("ls-files").splitlines()) | set(git("ls-files", "--others", "--exclude-standard").splitlines())
problems = []
for path in sorted(expected.keys() | present):
    if path not in expected:
        problems.append(f"not in the snapshot: {path}")
    elif path not in present:
        problems.append(f"missing from the working tree: {path}")
    elif git("hash-object", "--", path).strip() != expected[path]:
        problems.append(f"content differs: {path}")
if problems:
    print("NOT IDENTICAL to " + snapshot)
    print("\n".join(problems))
    sys.exit(1)
print(f"IDENTICAL: {len(expected)} files in the working tree equal snapshot {snapshot}")
PY
