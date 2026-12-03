#!/usr/bin/env bash
set -euo pipefail
umask 077

fail() { printf '%s\n' "$*" >&2; exit 2; }
private_dir() {
    local dir=$1
    [[ ! -L $dir && ( ! -e $dir || ( -d $dir && -O $dir ) ) ]] || fail "Refusing linked or foreign state directory: $dir"
    mkdir -p -- "$dir"
    [[ $(stat -c '%a' "$dir") == 700 ]] || fail "State directory needs mode 0700 on a Linux filesystem: $dir"
}
linux_binary() {
    [[ -f $1 && -x $1 && $(od -An -N4 -tx1 -- "$1") == *'7f 45 4c 46'* ]]
}

root=$(cd "$(dirname "$0")" && pwd -P)
mode=${CT_RUNTIME_MODE:-offline}
lab=${CT_LAB_RUNTIME:-"$root/../agent-integration-poc/sandbox/runtime"}
vendor="$lab/codex-cli/node_modules/@openai/codex-linux-x64/vendor/x86_64-unknown-linux-musl"
bin="$vendor/bin/codex"
resources="$vendor/codex-resources"
inference="$lab/product-inference"
case "$mode" in
    offline)
        state_name=${CT_STATE_NAME:-.lab-state}
        [[ $state_name == .lab-state || $state_name =~ ^\.smoke-[a-zA-Z0-9-]+$ ]] ||
            fail 'CT_STATE_NAME must be .lab-state or a dedicated .smoke-NAME.'
        state="$root/$state_name"
        [[ ${1:-} != --login && ${1:-} != --login-status && ${1:-} != --check-model ]] ||
            fail 'This action requires CT_RUNTIME_MODE=hosted.'
        ;;
    hosted)
        [[ -z ${CT_STATE_NAME:-} || $CT_STATE_NAME == .hosted-state ]] || fail 'Hosted sessions use .hosted-state.'
        state_name=.hosted-state
        [[ ${1:-} != --smoke-* || $1 == --smoke-hosted ]] || fail 'The automated lab smoke tests require CT_RUNTIME_MODE=offline.'
        parent=${CT_HOSTED_STATE_PARENT:-}
        if [[ -z $parent ]]; then
            case $(stat -f -c %T "$root") in
                v9fs|9p|drvfs|fuseblk) parent="${XDG_STATE_HOME:-$HOME/.local/state}/contexttree" ;;
                *) parent="$root" ;;
            esac
        fi
        [[ $parent == /* ]] || fail 'CT_HOSTED_STATE_PARENT must be an absolute Linux directory.'
        state="$parent/.hosted-state"
        if [[ ${1:-} == --smoke-hosted && ( -z ${CT_HOSTED_STATE_PARENT:-} || -e $state ) ]]; then
            fail 'The hosted smoke requires a fresh state directory from tests/run-smoke.sh hosted.'
        fi
        installed="${XDG_DATA_HOME:-$HOME/.local/share}/contexttree/codex-0.172.0/vendor/$(uname -m)-unknown-linux-musl/bin/codex"
        if [[ -n ${CT_CODEX_BIN:-} ]]; then
            bin="$CT_CODEX_BIN"
        elif ! linux_binary "$bin" && linux_binary "$installed"; then
            bin="$installed"
        elif ! linux_binary "$bin"; then
            bin=$(command -v codex || true)
            if [[ -n $bin ]] && ! linux_binary "$bin"; then
                # npm exposes a JS wrapper. Locate the executable from its installed Linux platform package.
                wrapper=$(realpath -- "$bin")
                package=$(dirname "$(dirname "$wrapper")")
                case $(uname -m) in
                    x86_64) arch=x64; triple=x86_64-unknown-linux-musl ;;
                    aarch64) arch=arm64; triple=aarch64-unknown-linux-musl ;;
                    *) fail 'Set CT_CODEX_BIN to a compatible native Linux Codex executable.' ;;
                esac
                for base in "$package/node_modules/@openai/codex-linux-$arch" "$package/../codex-linux-$arch" "$package"; do
                    for location in bin codex; do
                        candidate="$base/vendor/$triple/$location/codex"
                        if linux_binary "$candidate"; then bin="$candidate"; break 2; fi
                    done
                done
            fi
        fi
        linux_binary "$bin" || fail 'Set CT_CODEX_BIN to a native Linux Codex executable with App Server support.'
        bin=$(realpath -- "$bin")
        bin_dir=$(dirname "$bin")
        resources=${CT_CODEX_RESOURCES:-"$bin_dir/codex-resources"}
        if [[ -z ${CT_CODEX_RESOURCES:-} && ! -x $resources/bwrap ]]; then resources="$bin_dir/../codex-resources"; fi
        ;;
    *) fail 'CT_RUNTIME_MODE must be offline or hosted.' ;;
esac

if [[ ${1:-} == --check-cli ]]; then
    [[ $# == 1 ]] || fail 'Usage: bash run.sh --check-cli'
    linux_binary "$bin" || fail 'Codex Linux binary unavailable.'
    exec python3 -B "$root/contexttree/cli_check.py" "$bin"
fi
[[ -x $bin && -x $resources/bwrap ]] ||
    fail 'The Codex Linux executable and its codex-resources/bwrap are required. For hosted mode set CT_CODEX_BIN and, if needed, CT_CODEX_RESOURCES.'
command -v bwrap >/dev/null || fail 'Install the Linux bubblewrap package to launch ContextTree.'
common=(--die-with-parent --unshare-pid --proc /proc --dev /dev --tmpfs /tmp
        --ro-bind /usr /usr --symlink usr/bin /bin --symlink usr/lib /lib --symlink usr/lib64 /lib64
        --ro-bind /etc/ld.so.cache /etc/ld.so.cache --ro-bind /etc/passwd /etc/passwd --ro-bind /etc/group /etc/group
        --ro-bind "$bin" /runtime/codex --ro-bind "$resources" /runtime/codex-resources
        --setenv LANG C.utf8 --setenv PATH /usr/bin:/bin)
extra=(--setenv CT_RUNTIME_MODE "$mode")
if [[ $mode == offline ]]; then
    [[ -x $inference/build/bin/llama-server && -f $inference/model.gguf ]] ||
        fail 'The pinned llama.cpp/model bundle is missing. See README.'
    common+=(--unshare-net --ro-bind "$inference/build/bin" /runtime/llama --ro-bind "$inference/model.gguf" /runtime/model.gguf)
else
    # Hosted provider traffic uses system DNS and the distribution's public CA bundle.
    for path in /etc/resolv.conf /etc/hosts /etc/nsswitch.conf; do
        if [[ -r $path ]]; then common+=(--ro-bind "$(realpath -- "$path")" "$path"); fi
    done
    cert=/etc/ssl/certs/ca-certificates.crt
    for bundle in "$cert" /etc/pki/tls/certs/ca-bundle.crt /etc/ssl/ca-bundle.pem; do
        if [[ -r $bundle ]]; then break; fi
    done
    [[ -r $bundle ]] || fail 'Install the Linux ca-certificates package for hosted connections.'
    common+=(--ro-bind "$(realpath -- "$bundle")" "$cert" --setenv SSL_CERT_FILE "$cert")
    if [[ -n ${CT_HOSTED_MODEL:-} ]]; then extra+=(--setenv CT_HOSTED_MODEL "$CT_HOSTED_MODEL"); fi
    if [[ ${1:-} == --login || ${1:-} == --login-status ]]; then
        if [[ $1 == --login-status && $# == 1 ]]; then
            action=(login status)
        elif [[ $1 == --login && $# -le 2 && ( ${2:---device-auth} == --device-auth || ${2:-} == --with-api-key ) ]]; then
            action=(login "${2:---device-auth}")
        else
            fail 'Usage: bash run.sh --login [--device-auth|--with-api-key] or --login-status'
        fi
        private_dir "$state"
        private_dir "$state/provider"
        private_dir "$state/provider/codex"
        exec flock -n -E 75 "$state" env -i PATH=/usr/bin:/bin bwrap "${common[@]}" \
            --bind "$state/provider" /profile --setenv HOME /profile --setenv CODEX_HOME /profile/codex \
            --chdir /profile /runtime/codex -c 'cli_auth_credentials_store="file"' "${action[@]}"
    fi
    python3 -B "$root/contexttree/cli_check.py" "$bin"
    if [[ ${1:-} == --check-model ]]; then
        [[ $# == 1 ]] || fail 'Usage: bash run.sh --check-model'
        private_dir "$state"
        exec flock -n -E 75 "$state" env -i PATH=/usr/bin:/bin bwrap "${common[@]}" \
            --ro-bind "$root/contexttree" /app/contexttree --bind "$state" /state \
            --setenv HOME /state/ui-home "${extra[@]}" --chdir /app /usr/bin/python3 -B -m contexttree.hosted_check
    fi
fi

if [[ ${1:-} == --smoke-* ]]; then
    if [[ ( $state_name != .smoke-* && $mode != hosted ) || -z ${DISPLAY:-} || ${CT_OWNED_TEST_DISPLAY:-} != "$DISPLAY" ]]; then
        fail 'Synthetic input tests require the private Xvfb launcher in tests/run-smoke.sh.'
    fi
    extra+=(--setenv CT_OWNED_TEST_DISPLAY "$DISPLAY")
fi
[[ ${DISPLAY:-} =~ ^:([0-9]+)(\.[0-9]+)?$ ]] || fail 'ContextTree requires a local X11 display (Xorg, WSLg, XWayland or Xvfb).'
socket="/tmp/.X11-unix/X${BASH_REMATCH[1]}"
auth=${XAUTHORITY:-"$HOME/.Xauthority"}
[[ -S $socket ]] || fail 'The local X11 socket is unavailable. See README.'
if [[ -f $auth && -r $auth ]]; then
    extra+=(--ro-bind "$auth" /display-auth --setenv XAUTHORITY /display-auth)
elif [[ $mode != hosted || ! $socket -ef /mnt/wslg/.X11-unix/${socket##*/} ]]; then
    fail 'The local X11 display authorization is unavailable. See README.'
fi
private_dir "$state"
exec flock -n -E 75 "$state" env -i PATH=/usr/bin:/bin bwrap "${common[@]}" \
    --ro-bind /etc/fonts /etc/fonts --ro-bind /etc/X11 /etc/X11 --ro-bind "$socket" "$socket" \
    --ro-bind "$root/contexttree" /app/contexttree --ro-bind "$root/tests" /app/tests --bind "$state" /state \
    --setenv QT_QPA_PLATFORM xcb --setenv DISPLAY "$DISPLAY" --setenv HOME /state/ui-home \
    --setenv XDG_RUNTIME_DIR /state/xdg "${extra[@]}" --chdir /app /usr/bin/python3 -B -m contexttree "$@"
