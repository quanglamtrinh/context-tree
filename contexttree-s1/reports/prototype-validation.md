# Prototype validation

## Repository and scope

Standalone local branch `experiment/native-composable-workspace`. No original ContextTree repository or URL was available, so there is no upstream base or default-branch change. The experimental root/baseline is `4d216af`. The previous [lab](../../agent-integration-poc/README.md) supplied the official Codex 0.172.0, llama.cpp v1.1.0 and Qwen3-0.6B Q4_0 runtime; its project, profiles and source were not imported, edited or pushed.

| Area | Changed files and approach |
|---|---|
| Workspace and terminal | [ui.py](../contexttree/ui.py), [terminal.py](../contexttree/terminal.py): new Qt tree and node inspector, embedding real xterm with its PTY rather than reproducing Codex's UI. |
| State and decisions | [project.py](../contexttree/project.py): new local node, governance, receipt, checkpoint, and handoff records. Flat atomic JSON, no database or cloud state. |
| Native tools and sandbox | [runtime.py](../contexttree/runtime.py), [run.sh](../run.sh): adapt the Round 3 CLI/resume and App Server methods to isolated persistent state and bounded workers; new launcher. |
| Verification | [tests/](../tests/): project and file-scope tests, private-Xvfb full scenario and restart assertions. |

## Verified

RHEL 9.6 x86-64, Python 3.9 and PyQt5 5.15.9, xterm 366, private Xvfb, nested bubblewrap, Codex 0.172.0 and local inference. **Ten targeted unit tests and the full desktop scenario plus a separate restart passed.** The trace has six real native model turns with exact user/assistant item references. The successful keyboard test ran on owned Xvfb with native shell tooling disabled for the text-only fixture and sent input only to a visibly ready TUI. In normal use only the human types or pastes.

| Area | Check and result |
|---|---|
| Native workspace | Typed separately into Parent and Research; retained both original processes on switch; resized xterm to match the pane. Subsequent native input stayed on the correct IDs. [Research screen](../evidence/native-research.png). |
| Governance and selective context | Implementation received an exact compiled prompt containing 45 seconds but neither the research prompt nor the rejected 15-second alternative. Both Implementation and Parent later showed exact `Observed` receipts. [Observed parent prompt](../evidence/prepared-prompt-observed.png). |
| History and lineage | Retrieved native-originated completed turns through a separate scoped App Server. Forked Research at its first completed turn; the later turn was absent, and the alternative continued under a different exact ID. [Historical fork screen](../evidence/historical-fork.png). |
| Background | Disabled by default; enabling both controls allowed one historical ephemeral draft with a 45-second summary. A fresh history read and comparison of observed source turns found no mutation. The run logged 3,177 input, 66 cached input, and 98 output tokens; these are local counters, not cost savings. A repeat request at the same completed boundary was declined; explicit early cancellation of a different job kept no draft. In-flight interrupt after sampling begins was not separately verified. [Draft screen](../evidence/checkpoint-draft.png). |
| Artifact and publication | Captured a real assistant response and its hash. The reviewed 45-second finding went to the parent's local knowledge; the 30-second alternative was flagged as a conflict. Re-reading Parent confirmed its history was byte-for-byte unchanged before intentional delivery. A later manual-style paste placed only the 45-second accepted value in a real parent turn. |
| Restart and unavailable case | Started a fresh desktop process, reopened four exact saved IDs and recovered governance, original history, handoffs, checkpoint and artifact hash. A test node bound to a nonexistent ID got an unavailable state; the app did not create an alternate session and retained the draft. [Restart screen](../evidence/after-restart.png). |

[Sanitized workflow events](../evidence/workflow.jsonl) include the resource sample: with four terminals open, summed RSS was about **3.3 GiB** (`llama-server` 2.45 GiB, Codex processes 0.66 GiB, Qt/Python 0.16 GiB, xterm 0.06 GiB). Shared pages may appear more than once. This is a point sample, not a capacity target. Tests are reproducible with [run-smoke.sh](../tests/run-smoke.sh); see [README.md](../README.md) for runtime setup.

## Partial, failed, or blocked

- **Fixed launch failure:** The initial slim mount of the standalone binary could not start Codex's packaged background service. Pinned Codex exposes `--no-daemon`; its local native launch and resume paths were both retested with that flag. This is not shared live control.
- **Fixed paste failure:** `Ctrl+Shift+V` reached Codex's own image-paste handler rather than xterm's text selection. Xterm's standard `Shift+Insert` bound to `CLIPBOARD` produced the exact persisted compiled text. UTF-8 rendering is explicit; the Xvfb OCR test normalizes the pixels before detecting native readiness and sends nothing when it cannot verify readiness.
- **Fixed empty metadata:** An earlier model returned all requested keys with empty values. The prototype now rejects malformed and empty summaries and supplies the selected item as evidence. The final run produced a reviewable draft; it did not establish general model accuracy.
- **Observed a native permission prompt:** In an exploratory run with shell tooling available, the local model unexpectedly proposed a command despite a no-tools prompt. The terminal rendered [Codex's approval dialog](../evidence/native-approval-rendered.png) and the test supplied no approval or rejection. The successful synthetic text-only test disables the shell tool rather than trying to navigate that dialog.
- **Fixture decisions, not faked integration:** The runner supplies the synthetic project hierarchy, marks tasks complete, selects/accepts the tested facts, and exercises internal review/publication methods directly. Native threads, input, rendered screens, model replies, history, fork and IDs are real. No actual code implementation or test execution by the model was asserted; the artifact is a captured response.
- **Human-only checks:** A person did not type in the terminal during this run. Native approval and rejection, live-trusted hook changes in a running process, and daily-use benefit remain unverified. Hosted auth, provider billing, other providers and other OSes were not exercised. See the [manual workflow](../README.md#manual-interaction-and-approval-checks).
- **Prototype limits:** Single project, four open terminals, one local inference slot, selected completed history only, no live tool status inference, no TUI-internal session navigation tracking, no automated parent execution. The profile's project data are disposable. Background filesystem scope is restricted independently of prompt wording; do not treat ephemeral jobs as inherently safe.
