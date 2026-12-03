# WP1: the five sandbox results (handoff Section 2.9)

**Run:** `bash tests/s15/gates.sh c5576ee wp6`, i.e. `tests/s1/smoke-at.sh c5576ee wp6`.

- **Code:** the exported commit `c5576ee2ea`.
- **Namespace:** the one `run.sh` creates, on a private Xvfb display, with a disposable state.
- **Model and requests:** the pinned runtime and the local model; nothing was answered.
- **Files:** events in `wp6-events-c5576ee2ea.txt`, the result record in `wp6-c5576ee2ea.json`, and Turn Details as text and as a screenshot.

| # | Result | Evidence |
|---|---|---|
| 1 | **The sandbox launcher starts in the `run.sh` namespace.** | `codex sandbox -- true` exits 0, and "bubblewrap is unavailable" no longer appears. At `08730d4` the same check exited 101 (S1 `evidence/s1/wp6/`). |
| 2 | **A harmless read-only command runs in the sandbox.** | `codex sandbox -- ls -a` exits 0 and prints `.` and `..`, the empty node folder. |
| 3 | **A write that the read-only policy forbids is still denied.** | `codex sandbox -- sh -c 'echo x > ct-sandbox-write-probe'` exits 1 with "Read-only file system", and the file does not exist afterwards. A control without the provider's sandbox, in the same nested namespace, can write and remove a file there, so the denial comes from the provider's policy and not from the mount. |
| 4 | **A command issued by the model runs successfully.** | App Server test session, read-only sandbox, `on-request` approvals. Prompt 1: the model asked for an approval, which the observer refused without answering, and the turn was interrupted. Prompt 2 ("Use exec_command to run: ls -a"): the provider ran `/usr/bin/bash -lc 'ls -a'`, which completed with exit code 0. |
| 5 | **The provider records the command, and Turn Details shows it.** | The session was bound to the node. The ledger recorded one command (completed, exit 0, started by the agent at session start). The card reads "1 command recorded by the provider · 0 failed". Turn Details lists the recorded command, and its output (`.` and `..`) was fetched on demand without being stored. |

**What was mounted, and where:**

- `run.sh` mounts the bundle's own `codex-resources/` read-only at `/runtime/codex-resources`, beside `/runtime/codex`, and refuses to start without it.
- **Nested namespaces:** native terminals and non-restricted App Server processes get the same read-only mount. Restricted or private drafting processes (Build prompt, Suggest fields, checkpoint drafting) never do, so a command they attempt still cannot start. This was chosen by the user.
- **Unchanged:** the runtime bundle, the sandbox mode (read-only), the approval policy (`on-request`; `never` for restricted drafting), and network access (none).

**Turn Details note.** The note about provider-recorded commands stays accurate after the repair, and it was kept. A command can still be missing when an approval is not given, as with prompt 1 here, or when a process without the sandbox helper attempts one. An exit code can still come from the launcher in that case.
