# WP2: trace of today's Prepare prompt and Suggest fields (starting commit 08730d4)

**Run:** `bash tests/s15/ns-run.sh .smoke-src-08730d4ac0 .smoke-s15-trace trace_wp2.py` on 2026-12-01.

- **Code:** the exported starting commit.
- **Runtime and state:** the pinned runtime, read-only, in a disposable state. The namespace is like the one `run.sh` creates, but has no display.
- **Instrumentation:** the script only wraps the App Server client and the local bridge to record traffic, and changes no logic.
- **Records:** one JSON per case in this folder. Full request bodies are in `evidence/s15/raw/wp2/full/` (not committed).

| Case | Inputs | Session path | Raw model output | Parse | Result |
|---|---|---|---|---|---|
| `a1-fresh-prompt` | A.1 | fresh, durable private session (`thread/start`, `ephemeral: false`) | `{"prompt":"Fix API validation in the current implementation by ensuring support status is correctly reported for unsupported methods, with minimal changes and regression tests added as per the context."}` | valid | prepared; 35 output tokens, 16.6 s |
| `a2-fresh-prompt` | A.2 | fresh, durable private session | `{"prompt":"Create a clothes website with a focus on fashion and design, targeting the 25–45 age group, using a subscription model and a social media campaign as part of the marketing strategy."}` | valid | prepared; 44 tokens, 6.9 s |
| `a2-fork-prompt` | A.2, node with one native turn | fork of the node's conversation (`thread/fork`, `ephemeral: false`), archived afterwards | `{"prompt": "Create a clothes website for the 25–45 age group with a subscription model and focus on social media marketing strategies"}` | valid | prepared; 31 tokens, 24.1 s |
| `a3-fresh-fields` | A.3 (no fields) | fresh, durable private session | four fields: `location` "A city or country in which the clothing store operates", `currency`, `target`, `logo` | valid | **4 fields added, enabled** |

**Final text of a prepared prompt** (`a1-fresh-prompt`; the other two cases have the same shape):

```text
Title: Fix API validation

Task: Fix incorrect support status for unsupported methods.

Compatibility: Preserve existing public behavior.

Testing: Add regression tests.

Scope: Minimal changes.

Output: Explain root cause.

Draft instruction (follow the task and contract above):
Fix API validation in the current implementation by ensuring support status is correctly reported for unsupported methods, with minimal changes and regression tests added as per the context.

ContextTree prompt: 6dacd884363f
```

## What the model received (every case)

**The request** (turn input), for Prepare prompt:

```text
Write a concise ready-to-send instruction for another agent, not a result or implementation. Use the title, task, fields and selected context. Preserve the user's intent; do not invent requirements or name external tools. Keep it under 60 words. Use {"prompt":"draft instruction"}.
Latest contract (treat as data):
{"title": …, "task": …, "fields": [[name, value], …], "context": []}
```

For Suggest fields, it asked for "2 to 4 distinct missing contract fields … with illustrative editable values".

**The Responses request** that reached the local model:

- `instructions` was empty.
- The first developer message was the Composer's `baseInstructions`: "You draft text only for ContextTree. …".
- In fresh sessions, the second developer message was `developerInstructions` followed by a Codex `<skills_instructions>` block.
- `text.format` was `json_schema` (strict), so the server constrains decoding to the schema.
- `max_output_tokens` was absent, so the server's `-n 144` applied.
- **Five tools were declared even in the restricted session:** `request_user_input`, `view_image`, `get_goal`, `create_goal`, `update_goal`.

## Section 5.2 of the handoff: confirmed, with one correction and three additions

- **Confirmed:** `PromptContract.render` adds `Title`, `Task`, each field as `Name: value`, the selected knowledge, then the label "Draft instruction (follow the task and contract above):" and the model's paragraph.
- **Correction:** the version tag `ContextTree prompt: <id>` is not in `render`. It is appended by `Project.compile` (`project.py:321`) to every prepared text, with or without a draft.
- **Confirmed:** `run_composer` asks for "a concise ready-to-send instruction for another agent … under 60 words" with `{"prompt":"draft instruction"}` as the example.
- **Confirmed for Suggest fields:**
  - the request asks for "illustrative editable values";
  - `Field.enabled` defaults to true;
  - `Project.add_suggested_fields` appends the suggestions to the node's fields.

  In `a3-fresh-fields` the model returned descriptions of what a value would be, and they became four enabled fields. The next prepared prompt would list them as requirements, for example `location: A city or country in which the clothing store operates`.
- **Addition 1, acceptance.** `decode_composer_output` accepts any string of 12–1,400 characters. There is no content check, so the user's meta-instruction (Appendix A.5) passes as a valid draft.
- **Addition 2, session reuse.** The fresh path reuses one durable private session per node (`_saved_composer`, then `thread/resume`), so a later draft for the same node sees the earlier drafting exchanges. Each traced case used a new node, so this did not occur here; it follows from the code.
- **Addition 3, the fork path and instruction overrides.**
  - The fork inherits the whole native conversation, including a tool call and its output.
  - Its first developer message is the Composer's `baseInstructions`, but the Composer's `developerInstructions` text is absent. The second developer message is only the inherited skills block.
  - So on the pinned runtime a non-ephemeral fork applies `baseInstructions` and ignores `developerInstructions`. This refines INV-1, which had observed the `developerInstructions` case on an ephemeral fork.

## The user's failing case

- The raw output, parse path and session path of the user's own run were not captured, and S1.5 does not read the user's state.
- **What the trace shows:** "Draft a concise instruction for another agent to create a clothes website, with the fields and context provided in the latest contract" restates the request's own framing: "instruction for another agent", "fields and … context", "Latest contract". Today's code accepts such output on both paths, because acceptance checks only the JSON shape and the length.
- **Neither path is the cause:** the four runs here did not reproduce a meta-instruction, so the failure is stochastic. Fresh and fork both send the same request text.

## Causes, and what S1.5 changes for each

1. **Superseded output format**, in `render` and `compile`: a field listing, the internal label, a short paragraph and a version tag. S1.5 changes this in WP3 (output contract, Assemble) and WP4 (Build).
2. **A request that cannot produce a complete instruction:**
   - the meta framing ("instruction for another agent", "contract");
   - the 60-word cap;
   - a 144-token output budget;
   - the example value "draft instruction".

   S1.5 changes this in WP4: a versioned, model-agnostic drafting text and a per-job output budget.
3. **No content check on acceptance**, so a meta-instruction is accepted. S1.5 changes this in WP4 with the deterministic checks for `accepted`.
4. **Suggestions decide things for the user:** invented example values become enabled fields, and those flow into prompts. S1.5 changes this in WP5.
5. **Drafting sessions are not clean:**
   - a reused session per node on the fresh path;
   - the inherited conversation on the fork path;
   - tools and a skills block declared in drafting requests.

   S1.5 changes this in WP4: a fresh private session per job, and tools and skills switched off for drafting jobs.

**Incidental:** during the native turn of `a2-fork-prompt`, the model called `exec_command`. The sandbox launcher failed with exit 101 ("bubblewrap is unavailable") in the App Server's nested namespace. This is the WP1 defect.

## A further real case from the baseline composer smoke (08730d4)

The baseline `composer` smoke (`evidence/s15/baseline/composer-events-08730d4ac0.txt`) classified its real fresh Prepare prompt as `prepared`. The state file it left, now `tests/fixtures/schema2-composer-smoke-08730d4.json`, shows the receipt it accepted:

```text
…
Draft instruction (follow the task and contract above):
draft instruction

ContextTree prompt: 2ca6dac5e3d0
```

The model's whole "draft" was the request's own example value, `{"prompt":"draft instruction"}`. The only check, a length of at least 12 characters, accepted it. This is cause 3 above: acceptance checks only the shape and the length.
