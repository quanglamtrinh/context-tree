# The original prototype and the runtime bundle, before and after CW

Taken with `tests/s1/state_snapshot.sh` (read-only) before any change (`../state-before/`), and after the final gates,
the migration rehearsal and the launch check (`./`).

| File | Before vs after |
|---|---|
| `repo-state.txt` (prototype: branch, HEAD, diff digests, every file's sha256; research lab) | byte-identical |
| `runtime-listing.tsv` (6,982 entries of `codex-cli` and `product-inference`, with sizes and times) | byte-identical |
| `runtime-key-sha256.txt` (`codex` `ad83b94c…`, `llama-server` `c2a111b9…`, `model.gguf` `da2572f1…`) | byte-identical |

The state before is also byte-identical to the S2R state after (`../../s2r/state-after/`). The prototype stays on
`experiment/native-composable-workspace` with the modified and untracked files S2 recorded.
