# CW-F1 implementation

CW-F1 is implemented and pending user acceptance.

The inspected baseline was `dd9da58`. Fresh Fallback still called `Project.create()` without its description and
then overwrote the initialized Objective with an empty string. The persisted project schema was version 6.

## Changes

- `contexttree/project.py` uses `Node.objective` and an `objective` argument on `Project.create()`.
  Creation trims Objective and defaults it to the validated Title when blank. The existing node ID, parent,
  Origin, context copies, discovery defaults and registration logic are preserved.
- `contexttree/ui.py` passes descriptions to the canonical initializer for fork completion and Fresh Fallback.
  Fresh Fallback assigns its prepared Intent separately. Manual creation, adoption, Objective editing and
  Prompt Builder use the renamed field. Workflow-specific session, receipt and backlog processing stay in their handlers.
- Tests and active probe code use the new property and keyword. Historical fixtures retain their original keys.
  A schema 6 fixture derived from the existing schema 5 CW fixture exercises exact text and empty Objective preservation.

## Persistence

Schema 7 replaces the stored node key `task` with `objective`. Migration 6 uses the existing migration registry,
backup and save mechanism. The original Objective string is transferred exactly, including empty text and whitespace.
Missing or non-string legacy values and conflicting keys cause migration to fail with the original state untouched.
Earlier supported schemas continue through the existing chain. Current-schema nodes require a string Objective.
There is no compatibility property named `Node.task`.

Creation is the only place that applies the Title fallback. Loading, renaming and editing apply their own existing
semantics. Duplicate Titles continue to have distinct IDs. Editing Objective keeps the node's Intent.

## Validation

Focused regressions cover fresh fallback with empty and explicit descriptions, default and explicit Objective
normalization, independent edits, exact migration preservation, backup permissions, migration failure and reopening.
The full suite passed with 331 tests in 128.175 seconds under Ubuntu WSL with offscreen Qt.
After adding the final GUI independence regression, the focused creation, migration and workspace run passed
all 48 tests. Git whitespace validation also passed. Native inference and the manual acceptance checklist
have not been run for this change.

## User acceptance

- Create a root with Title only, then with an explicit Objective. Check the stored Objective in Prompt.
- Create a manual child with Title only. Check Objective equals Title.
- Fork a suggested task and start a saved task. Check description becomes Objective, with Title as the blank fallback.
- Use Fresh Fallback with an empty description. Check Objective equals Title and the prepared instruction is available.
- Rename a node and check Objective. Edit Objective and check Intent.
- Restart with an older project. Check the backup, IDs, hierarchy, sessions, fields, findings and receipts.
- Build a prompt and check that it uses the selected node's Objective and next Intent.

The only added migration decision is rejecting simultaneous legacy and current Objective keys even when equal,
so ambiguous state requires explicit repair. Existing empty Objectives require user editing if desired.
CW-F2 and later stages remain deferred. Manual acceptance is pending.
