#!/usr/bin/env bash
# Run a command next to the pinned Codex binary in an offline namespace, against one of the
# working copy's own disposable states (.smoke-*). Never used with .lab-state or a personal profile.
# Usage: tests/s1/probe_ns.sh .smoke-NAME <command...>
set -euo pipefail
root=$(cd "$(dirname "$0")/../.." && pwd -P)
lab=${CT_LAB_RUNTIME:-"$root/../agent-integration-poc/sandbox/runtime"}
bin="$lab/codex-cli/node_modules/@openai/codex-linux-x64/vendor/x86_64-unknown-linux-musl/bin/codex"
state_name=$1; shift
[[ $state_name =~ ^\.smoke-[a-zA-Z0-9-]+$ ]] || { echo 'State must be a dedicated .smoke-NAME' >&2; exit 2; }
state="$root/$state_name"
[[ -d $state/provider/codex && ! -L $state ]] || { echo "No provider profile in $state" >&2; exit 2; }
# Investigation only (WP6 check 3): CT_PROBE_RESOURCES=1 also mounts the bundle's codex-resources/ beside the binary.
extra=()
if [[ ${CT_PROBE_RESOURCES:-} == 1 ]]; then
    extra=(--ro-bind "$(dirname "$bin")/../codex-resources" /runtime/codex-resources)
fi
exec env -i PATH=/usr/bin:/bin HOME=/profile CODEX_HOME=/profile/codex LANG=C.utf8 PYTHONDONTWRITEBYTECODE=1 \
  /usr/bin/bwrap --die-with-parent --unshare-net --unshare-pid \
  --ro-bind /usr /usr --symlink usr/bin /bin --symlink usr/lib /lib --symlink usr/lib64 /lib64 \
  --ro-bind /etc/passwd /etc/passwd --ro-bind /etc/group /etc/group --ro-bind /etc/ld.so.cache /etc/ld.so.cache \
  --dev-bind /dev /dev --proc /proc --tmpfs /tmp \
  --ro-bind "$bin" /runtime/codex "${extra[@]}" --bind "$state/provider" /profile --ro-bind "$state/workspace" /work \
  --ro-bind "$root/tests/s1" /probe --ro-bind "$root/contexttree" /app/contexttree --chdir /work "$@"
