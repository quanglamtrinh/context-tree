# State after S2R, compared with the state before

Both snapshots were taken with `tests/s1/state_snapshot.sh`, which only reads:

- **before:** at the start of the task (`evidence/s2r/state-before/`, 2026-12-02T11:10:01-08:00);
- **after:** after the final gates and the launch check (`evidence/s2r/state-after/`, 2026-12-02T15:06:45-08:00).

| File | Covers | Result |
|---|---|---|
| `repo-state.txt` | The original prototype: status and branch, HEAD, digests of its uncommitted and staged diffs, and the SHA-256 of every file outside `.git`, `.lab-state` and `.smoke-*`. Also the research lab repository's status, HEAD, and diff digest | **Byte-identical** |
| `runtime-listing.tsv` | The runtime bundle's `codex-cli` and `product-inference`: all 6,982 entries, with path, size, modification time, and type. Listing digest `abe6f7bc56a5d04a…` | **Byte-identical** |
| `runtime-key-sha256.txt` | The SHA-256 of `codex` (`ad83b94c…`), `llama-server` (`c2a111b9…`), and `model.gguf` (`da2572f1…`) | **Byte-identical** |

The original prototype and the runtime bundle are unchanged. Both snapshots are also byte-identical to the S2 state
after (`evidence/s2/state-after/`). The user's `.lab-state` was neither read nor snapshotted.
