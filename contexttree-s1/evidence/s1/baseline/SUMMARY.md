# WP0 baseline (task S1), snapshot commit f2b66ca, before any S1 change

Run on 2026-12-01 in `~/contexttree-lab/contexttree-s1`, disposable `.smoke-validation-*` state, private Xvfb (xvfb-run -a), pinned runtime used read-only.

| Command | Result | Evidence |
|---|---|---|
| `python3 -B -m unittest discover -s tests -v` | 17 tests, OK | `unittest.log` |
| `bash tests/run-smoke.sh full` (`--smoke-full` + `--smoke-restart`) | PASS, exit 0, 2m11s | `smoke-full.events.txt`; raw log `evidence/s1/raw/baseline-smoke-full.log` (not committed) |
| `bash tests/run-smoke.sh composer` (`--smoke-composer` + `--smoke-composer-restart`), unrepaired tests | PASS, exit 0, 2m26s | `smoke-composer.events.txt`; raw log `evidence/s1/raw/baseline-smoke-composer.log` |

The unrepaired Composer smoke passed on this single run. INV-1 recorded a FAIL at `tests/smoke.py:335` on the same code (truncated model JSON). The step's outcome depends on stochastic model output; one pass does not show that it is reliable. Fixture keystrokes and real local inference (Qwen3-0.6B); no human interaction.
