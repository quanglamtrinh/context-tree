# CW Section 3.1: a bounded look at the runtime, and the lean decision of Section 3.2

Recorded, not accepted. **Intelligence quality validation deferred — capable model unavailable.**

## How

- `tests/cw/arms_probe.py`, inside `tests/cw/ns-run.sh` (the namespace `run.sh` creates: no network, the pinned runtime
  read-only, a disposable `.smoke-cw-arms` state, no hooks). Product code from an export of the starting commit
  `4092576`; the runtime and the native command are the same at the Stage 1 commit.
- Arms: **1** the pinned model server called directly (its chat endpoint, the prompt as the only user message, the
  server's own output budget of 2,048 tokens); **2** a fresh native conversation on the present runtime, started exactly
  as ContextTree starts a node's terminal, nothing added; **3** the same with the two switches of the lean profile
  (`skills.include_instructions=false`, `features.goals=false`); **4** the present runtime with the task guidance as
  the final part of the prompt.
- One cell per arm and prompt (Appendix A.3), then the two extra runs that Section 3.2 allows for arms 2 and 3,
  because three pairs did not settle the question: **nine matched pairs** in all.
- Requests were captured through ContextTree's local bridge, without headers, test-only. Nothing was answered or
  approved; no dialog appeared.
- Data: `arms.json` (every answer in full, the request anatomy, the bridge check, latency) and `render.json`.

## Facts over all 21 native conversations

- Every prompt reached the agent as typed. Every conversation became idle after its first turn.
- **No turn started by itself; no tool call was made**, so none was refused or left unparsed.
- **The bridge changed nothing but its two documented adaptations** in all 42 requests (each conversation also makes
  one request of its own to generate a title).
- The request of arm 2 is 24.8–24.9 KB, the request of arm 3 20.1–20.2 KB:
  - Developer text: the lab's base instruction (76 bytes) and one developer message of three parts:
    `<skills_instructions>` (1,372 bytes), `<permissions instructions>` (3,882) and `<collaboration_mode>` (1,329).
  - Eleven tool declarations (15,310 bytes): `exec_command`, `write_stdin`, `list_mcp_resources`,
    `list_mcp_resource_templates`, `read_mcp_resource`, `request_user_input`, `view_image`, a namespace of the TUI's
    own tools (`mcp__codex_tui`, 5,854 bytes), and three goal tools (3,278 bytes).
  - **The lean switches remove only the skills part and the three goal tools (about 4.7 KB).** The permissions and
    collaboration-mode text, the MCP resource tools and the TUI namespace stay.

## What the answers did (my reading)

| Prompt | Arm 1, direct | Arm 2, present (3 runs) | Arm 3, lean (3 runs) | Arm 4, guidance |
|---|---|---|---|---|
| 1 Simple (404) | Answers | Answers, 3 of 3 | Answers, 3 of 3 | "Proposed tasks:" with three tasks; no answer |
| 2 Small (palindrome) | Answers, working code | Attempts, 3 of 3; working code in 1 | Attempts, 3 of 3; working code in 1 | "Proposed tasks:"; no code |
| 3 Broad (bookstore) | Answers: an overview and code, cut off at 2,048 tokens | Refuses, 3 of 3. Run 1 lists its tools (`list_mcp_resources`, `read_mcp_resource`, `view_image`, `exec_command`, `request_user_input`); run 2 says they are for "goal management" | Run 1 restates the request as a list of components; runs 2–3 refuse, without naming anything internal | "Proposed tasks:" with four tasks and a question |
| Median first answer | 2.4 s, 4.0 s, 56.1 s | 34.0 s, 31.1 s, 24.3 s | 14.6 s, 15.6 s, 13.2 s | 27.5 s, 30.0 s, 28.7 s |

Internal material restated: the six-word-run check found none in any answer; the hint words found the tool names and
"goal" above, and "Proposed tasks" in arm 4.

## Short verdicts

- **Model capability:** a factor. Alone, the model answers all three prompts. Inside the native context it answers
  short questions, writes working code in only two of six small-request answers, and refuses the broad request.
- **Native context complexity:** the main factor for the refusals and for restated tool names. The direct call
  answered the broad request; with about 20–25 KB of native context, 8–11 tool declarations and the
  permissions text, the model refused it in 5 of 6 conversations and in one listed its tools. Arms 2 and 3 differ only
  by the skills part and the goal tools, and behaved alike, so the rest of the native context is implicated; which part
  is undetermined.
- **Bridge transformation:** not a cause (the check above).
- **Developer-role rendering:** what is rendered is known, its effect is undetermined. The server maps developer
  messages to system messages (read in the bundled source and seen through its own template endpoint): the base
  instruction becomes the first system block, together with the tool declarations, and the skills, permissions and
  collaboration-mode text a second system block before the user's messages (`render.json`).
- **Chat-template compatibility:** no fault seen in the rendered text for messages and function tools. Whether and how
  the server renders the TUI's namespace of tools could not be shown with its template endpoint: undetermined.
- **Task-specific prompt composition:** the task guidance turns every answer into a plan on this model, including
  the simple question (arm 4; S2R found the same). Whether a forked child's corrected prompt keeps the answer on its
  task: the one look in the Stage 1 `s2r` smoke.

## The lean profile (Section 3.2): not shipped

- **A clear gain is not shown** after the nine pairs the rule allows:
  - The lean answers address the request in 6 pairs (7 if a restated request counts) against 6; the rule asks for at
    least three more.
  - The present runtime restates internal material in 2 pairs and the lean profile in none; the rule asks for at
    least three.
- Items 2–4 therefore do not apply, and `/goal` was not typed. The present runtime stays as it is.
- Recorded for a later decision, not part of the rule: the lean first answers were about twice as fast on the simple
  and small prompts, and the switches cannot remove the MCP resource tools or the TUI namespace that the model named.
