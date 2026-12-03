"""Read-only App Server probe for S1. Runs inside tests/s1/probe_ns.sh; never answers server requests.

Usage: python3 /probe/probe_rpc.py '<json list of [method, params]>'
Prints each response compactly (long strings shortened).
"""
import json
import os
import select
import subprocess
import sys
import time

ALLOWED = {"thread/list", "thread/read", "thread/turns/list", "thread/items/list", "thread/loaded/list"}


def shorten(value, limit=160):
    if isinstance(value, str):
        return value if len(value) <= limit else value[:limit] + f"...(+{len(value) - limit})"
    if isinstance(value, list):
        return [shorten(v, limit) for v in value]
    if isinstance(value, dict):
        return {k: shorten(v, limit) for k, v in value.items()}
    return value


def main():
    calls = json.loads(sys.argv[1])
    proc = subprocess.Popen(["/runtime/codex", "app-server", "--listen", "stdio://"], stdin=subprocess.PIPE,
                            stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, bufsize=0)
    buf = bytearray()
    seq = 0

    def call(method, params, timeout=20):
        nonlocal seq, buf
        if method != "initialize" and method not in ALLOWED:
            raise SystemExit(f"probe refuses non-read method {method}")
        seq += 1
        proc.stdin.write((json.dumps({"id": seq, "method": method, "params": params}) + "\n").encode())
        end = time.time() + timeout
        while time.time() < end:
            while b"\n" in buf:
                line, _, rest = bytes(buf).partition(b"\n")
                buf = bytearray(rest)
                msg = json.loads(line)
                if msg.get("id") == seq and "method" not in msg:
                    return msg
            ready = select.select([proc.stdout], [], [], 0.2)[0]
            if ready:
                chunk = os.read(proc.stdout.fileno(), 1 << 20)
                if not chunk:
                    return {"error": "app-server exited"}
                buf.extend(chunk)
        return {"error": "timeout"}

    call("initialize", {"clientInfo": {"name": "s1-probe", "version": "0.0.1"}})
    proc.stdin.write((json.dumps({"method": "initialized", "params": {}}) + "\n").encode())
    for method, params in calls:
        reply = call(method, params)
        print(json.dumps({"method": method, "params": params, "reply": shorten(reply)}, ensure_ascii=False))
    proc.terminate()
    proc.wait(5)


main()
