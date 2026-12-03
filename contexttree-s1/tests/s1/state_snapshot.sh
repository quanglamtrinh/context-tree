#!/usr/bin/env bash
# Copy of ~/contexttree-lab/investigations/inv1/probes/state_snapshot.sh (INV-1), reused unchanged by task S1.
# Read-only snapshot of original repositories and runtime bundle. Usage: state_snapshot.sh OUTDIR
set -euo pipefail
out=$1; mkdir -p "$out"
P=$HOME/contexttree-lab/contexttree-prototype
L=$HOME/contexttree-lab/agent-integration-poc
R=$L/sandbox/runtime
{
  echo "## prototype"
  git -C "$P" --no-optional-locks status --short --branch
  git -C "$P" --no-optional-locks rev-parse HEAD
  printf 'diff-HEAD-sha256 '; git -C "$P" --no-optional-locks diff HEAD | sha256sum
  printf 'staged-diff-sha256 '; git -C "$P" --no-optional-locks diff --cached | sha256sum
  for f in contexttree/composer.py contexttree/responses_bridge.py tests/test_composer.py tests/test_responses_bridge.py; do
    (cd "$P" && sha256sum "$f"); done
  echo "## prototype all non-.git non-ignored-state files (sha256)"
  (cd "$P" && find . -path ./.git -prune -o -path ./.lab-state -prune -o -name '.smoke-*' -prune -o -type f -print | LC_ALL=C sort | xargs -d '\n' sha256sum)
  echo "## prototype top-level entries"
  (cd "$P" && ls -A | LC_ALL=C sort)
  echo "## research lab"
  if git -C "$L" rev-parse --git-dir >/dev/null 2>&1; then
    git -C "$L" --no-optional-locks status --short --branch
    git -C "$L" --no-optional-locks rev-parse HEAD
    printf 'diff-HEAD-sha256 '; git -C "$L" --no-optional-locks diff HEAD | sha256sum
  else echo "not a git repository"; fi
} > "$out/repo-state.txt" 2>&1
# Runtime bundle parts used by the prototype: codex-cli and product-inference
(cd "$R" && find codex-cli product-inference -printf '%p\t%s\t%T@\t%y\n' | LC_ALL=C sort) > "$out/runtime-listing.tsv"
(cd "$R" && sha256sum codex-cli/node_modules/@openai/codex-linux-x64/vendor/x86_64-unknown-linux-musl/bin/codex \
   product-inference/build/bin/llama-server product-inference/model.gguf) > "$out/runtime-key-sha256.txt"
echo "snapshot written to $out"
