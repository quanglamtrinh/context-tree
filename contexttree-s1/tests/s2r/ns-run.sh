#!/usr/bin/env bash
# Run a Python script from tests/s2r inside the kind of namespace run.sh creates, without a display: no network, its
# own PID namespace, the pinned runtime read-only (including the provider's sandbox helper, as run.sh mounts it), and
# a disposable .smoke-* state at /state. The contexttree package comes from <source-root>, e.g. an exported commit.
# tests/s2 is mounted too, for its tmux helpers. Same rules as tests/s2/ns-run.sh.
# Usage: tests/s2r/ns-run.sh <source-root> <.smoke-NAME> <script in tests/s2r> [args...]
set -euo pipefail
umask 077
root=$(cd "$(dirname "$0")/../.." && pwd -P)
src=$(cd "$1" && pwd -P)
state_name=$2
script=$3
shift 3
[[ $state_name =~ ^\.smoke-[a-zA-Z0-9-]+$ ]] || { echo 'State must be a dedicated .smoke-NAME' >&2; exit 2; }
[[ $script =~ ^[a-z0-9_]+\.py$ && -f $root/tests/s2r/$script ]] || { echo "Unknown script $script" >&2; exit 2; }
lab=${CT_LAB_RUNTIME:-"$root/../agent-integration-poc/sandbox/runtime"}
vendor="$lab/codex-cli/node_modules/@openai/codex-linux-x64/vendor/x86_64-unknown-linux-musl"
bin="$vendor/bin/codex"
resources="$vendor/codex-resources"
inference="$lab/product-inference"
state="$root/$state_name"
if [[ -L $state || ( -e $state && ! -O $state ) ]]; then
    echo 'Refusing to mount a linked or foreign state directory.' >&2
    exit 2
fi
mkdir -p "$state"
chmod 700 "$state"
exec flock -n -E 75 "$state" env -i PATH=/usr/bin:/bin bwrap \
    --die-with-parent --unshare-net --unshare-pid --proc /proc --dev /dev --tmpfs /tmp \
    --ro-bind /usr /usr --symlink usr/bin /bin --symlink usr/lib /lib --symlink usr/lib64 /lib64 \
    --ro-bind /etc/ld.so.cache /etc/ld.so.cache --ro-bind /etc/passwd /etc/passwd --ro-bind /etc/group /etc/group \
    --ro-bind /etc/fonts /etc/fonts \
    --ro-bind "$src/contexttree" /app/contexttree --ro-bind "$root/tests/s2" /app/s2 --ro-bind "$root/tests/s2r" /app/s2r \
    --ro-bind "$bin" /runtime/codex --ro-bind "$resources" /runtime/codex-resources \
    --ro-bind "$inference/build/bin" /runtime/llama \
    --ro-bind "$inference/model.gguf" /runtime/model.gguf --bind "$state" /state \
    --setenv HOME /state/ui-home --setenv XDG_RUNTIME_DIR /state/xdg --setenv LANG C.utf8 \
    --setenv PATH /usr/bin:/bin --chdir /app \
    /usr/bin/python3 -B "/app/s2r/$script" "$@"
