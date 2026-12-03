#!/usr/bin/env bash
set -euo pipefail
umask 077
cd "$(dirname "$0")/.."
mode=${1:-full}
if [[ $mode == hosted ]]; then
    export CT_HOSTED_STATE_PARENT
    CT_HOSTED_STATE_PARENT=$(mktemp -d)
    printf 'Dedicated hosted test state: %s\n' "$CT_HOSTED_STATE_PARENT" >&2
    unset CT_STATE_NAME
    export CT_RUNTIME_MODE=hosted
    display_scope=()
    # WSLg mounts its socket directory read-only. Give Xvfb its own writable mount.
    if [[ ! -w /tmp/.X11-unix && -d /mnt/wslg/.X11-unix ]]; then
        display_scope=(bwrap --bind / / --dev-bind /dev /dev --proc /proc --perms 01777 --tmpfs /tmp/.X11-unix --)
    fi
    exec "${display_scope[@]}" xvfb-run -a -s '-screen 0 1700x1060x24 -nolisten tcp' bash -c '
        export CT_OWNED_TEST_DISPLAY="$DISPLAY"
        exec timeout -k 5s 90s bash run.sh --smoke-hosted'
fi
case "$mode" in native|full|composer|s1|wp6|model-pin|cw|s2|s2-nav|s2-update|s2r|s2r-hooks) ;; *) echo 'Usage: bash tests/run-smoke.sh [native|full|composer|s1|wp6|model-pin|cw|s2|s2-nav|s2-update|s2r|s2r-hooks]' >&2; exit 2;; esac
state=$(mktemp -d .smoke-validation-XXXXXXXX)
printf 'Dedicated test state: %s\n' "$state" >&2
export CT_STATE_NAME="$state" MODE="$mode"
export LIBGL_ALWAYS_SOFTWARE=1
export __EGL_VENDOR_LIBRARY_FILENAMES=/usr/share/glvnd/egl_vendor.d/50_mesa.json
xvfb-run -a -s '-screen 0 1700x1060x24 -extension GLX -nolisten tcp' bash -c '
    set -e
    export CT_OWNED_TEST_DISPLAY="$DISPLAY"
    if [ "$MODE" = s1 ]; then
        timeout -k 6s 2400s bash run.sh --smoke-s1
        set +e
        timeout -k 6s 300s bash run.sh --smoke-s1-crash
        code=$?
        set -e
        if [ "$code" != 70 ]; then echo "The partial-failure phase exited with $code instead of 70." >&2; exit 1; fi
        timeout -k 6s 900s bash run.sh --smoke-s1-restart
        exit 0
    fi
    if [ "$MODE" = s2 ]; then
        timeout -k 6s 3600s bash run.sh --smoke-s2
        timeout -k 6s 600s bash run.sh --smoke-s2-restart
        timeout -k 6s 600s bash run.sh --smoke-s2-restart
        exit 0
    fi
    if [ "$MODE" = s2-nav ]; then
        timeout -k 6s 2400s bash run.sh --smoke-s2-nav
        exit 0
    fi
    if [ "$MODE" = s2-update ]; then
        timeout -k 6s 1500s bash run.sh --smoke-s2-update
        timeout -k 6s 600s bash run.sh --smoke-s2-update-restart
        exit 0
    fi
    if [ "$MODE" = s2r ]; then
        timeout -k 6s 5400s bash run.sh --smoke-s2r
        timeout -k 6s 900s bash run.sh --smoke-s2r-restart
        timeout -k 6s 900s bash run.sh --smoke-s2r-restart
        exit 0
    fi
    if [ "$MODE" = s2r-hooks ]; then
        timeout -k 6s 3000s bash run.sh --smoke-s2r-hooks
        exit 0
    fi
    if [ "$MODE" = cw ]; then
        timeout -k 6s 2700s bash run.sh --smoke-cw
        timeout -k 6s 600s bash run.sh --smoke-cw-restart
        exit 0
    fi
    if [ "$MODE" = wp6 ]; then
        timeout -k 6s 1900s bash run.sh --smoke-wp6
        exit 0
    fi
    timeout -k 6s 320s bash run.sh "--smoke-$MODE"
    if [ "$MODE" = full ]; then
        timeout -k 6s 75s bash run.sh --smoke-restart
    elif [ "$MODE" = composer ]; then
        timeout -k 6s 140s bash run.sh --smoke-composer-restart
    fi
'
