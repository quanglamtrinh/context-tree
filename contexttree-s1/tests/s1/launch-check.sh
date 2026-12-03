#!/usr/bin/env bash
# Launch check (S1 WP8): start the build exactly as a person would (`bash run.sh`, no test mode) on a private Xvfb
# display with the disposable state .smoke-launch-check, confirm that the main window appears, take a screenshot,
# then close the application with SIGTERM sent only to the process tree this script started.
# Usage: bash tests/s1/launch-check.sh [OUTDIR]
# CT_LAUNCH_STATE names another disposable .smoke-* state; CT_LAUNCH_FRESH=0 keeps an existing one (migration test).
set -euo pipefail
umask 077
root=$(cd "$(dirname "$0")/../.." && pwd -P)
out=${1:-"$root/evidence/s1/raw/launch-check"}
mkdir -p "$out"
cd "$root"
state=${CT_LAUNCH_STATE:-.smoke-launch-check}
[[ $state =~ ^\.smoke-[a-zA-Z0-9-]+$ ]] || { echo "The launch check uses a .smoke-NAME state only." >&2; exit 2; }
if [[ ${CT_LAUNCH_FRESH:-1} == 1 && -e $state ]]; then rm -rf -- "${root:?}/$state"; fi
export LIBGL_ALWAYS_SOFTWARE=1 OUT="$out" STATE_NAME="$state"
export __EGL_VENDOR_LIBRARY_FILENAMES=/usr/share/glvnd/egl_vendor.d/50_mesa.json
xvfb-run -a -s '-screen 0 1500x950x24 -extension GLX -nolisten tcp' bash -c '
    set -euo pipefail
    CT_STATE_NAME="$STATE_NAME" bash run.sh > "$OUT/app.log" 2>&1 &
    launcher=$!
    window=""
    for _ in $(seq 1 90); do
        window=$(xdotool search --name "^ContextTree" 2>/dev/null | head -1 || true)
        [[ -n $window ]] && break
        kill -0 "$launcher" 2>/dev/null || break
        sleep 1
    done
    if [[ -z $window ]]; then echo "No ContextTree window appeared." >&2; kill -TERM "$launcher" 2>/dev/null || true; exit 1; fi
    sleep 4
    xdotool getwindowname "$window" > "$OUT/window-title.txt"
    import -window root "$OUT/launch.png"
    app=$(python3 - "$launcher" <<"PY"
import os, sys
root = int(sys.argv[1])
children = {}
for entry in os.listdir("/proc"):
    if entry.isdigit():
        try:
            fields = open(f"/proc/{entry}/stat").read().rsplit(")", 1)[1].split()
            children.setdefault(int(fields[1]), []).append(int(entry))
        except OSError:
            pass
stack, tree = [root], []
while stack:
    pid = stack.pop()
    tree.append(pid)
    stack.extend(children.get(pid, []))
for pid in tree:
    try:
        cmd = open(f"/proc/{pid}/cmdline", "rb").read().split(b"\0")
    except OSError:
        continue
    if cmd[:1] == [b"/usr/bin/python3"] and b"contexttree" in cmd:
        print(pid)
        break
PY
)
    [[ -n $app ]] || { echo "The application process was not found in this launch tree." >&2; exit 1; }
    kill -TERM "$app"
    set +e
    wait "$launcher"
    code=$?
    set -e
    echo "$code" > "$OUT/exit-code.txt"
    [[ $code == 0 ]] || { echo "The application exited with $code after SIGTERM." >&2; exit 1; }
'
ls -la "$root/$state" > "$out/state-listing.txt"
stat -c '%a %n' "$root/$state" >> "$out/state-listing.txt"
printf 'Launch check passed: window "%s", state %s\n' "$(cat "$out/window-title.txt")" "$root/$state"
