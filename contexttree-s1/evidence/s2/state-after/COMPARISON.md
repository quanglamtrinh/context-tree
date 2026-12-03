# State after S2, compared with the state before

Both snapshots were taken with `tests/s1/state_snapshot.sh`, which only reads:

- **before:** at the start of the task (`evidence/s2/state-before/`, 2026-12-01T23:47:32-08:00);
- **after:** after the final gates (`evidence/s2/state-after/`, 2026-12-02T02:35:27-08:00).

| File | Covers | Result |
|---|---|---|
| `repo-state.txt` | The original prototype: status and branch, HEAD, digests of its uncommitted and staged diffs, and the SHA-256 of every file outside `.git`, `.lab-state` and `.smoke-*`. Also the research lab repository's status, HEAD, and diff digest | **Byte-identical** |
| `runtime-listing.tsv` | The runtime bundle's `codex-cli` and `product-inference`: all 6,982 entries, with path, size, modification time, and type. Listing digest `abe6f7bc56a5d04a…` | **Byte-identical** |
| `runtime-key-sha256.txt` | The SHA-256 of `codex`, `llama-server`, and `model.gguf` | **Byte-identical** |

The original prototype and the runtime bundle are unchanged. The user's `.lab-state` was neither read nor snapshotted.
