# S1.5 outcome record: intelligence on the lab model (handoff Section 9.3)

**Intelligence quality validation deferred — capable model unavailable.**

This is my assessment, for later comparison with a capable model. It is not product acceptance. Structural acceptance below means only that an output passed the deterministic checks of handoff Section 2.5; it says nothing about how good the text is.

## How the runs were made

- **Command:** `bash tests/s15/quality.sh 12e8d35 evidence/s15/raw/p1/quality` on 2026-12-01.
  - The code is the exported commit `12e8d35`, the priority-1 product code.
  - The pinned runtime is used read-only, with a disposable state and no display.
  - Jobs ran one at a time, each in a fresh private session.
- **Model:** Qwen3-0.6B (`ct-qwen3`), through the job bridge.
- **What reached the model:** all 20 requests declared no tools and carried `max_output_tokens = 1024`.
- **Inputs:** Appendix A.1 and A.2, with their four fields each.
- **Data:** results, timing, tokens, raw model text and what was applied are in `runs-12e8d35ba8.json`.

| Job | Input | Runs | Result | Time per job | Output tokens |
|---|---|---|---|---|---|
| Build prompt | A.1 | 5 | 5 accepted | 10.6–14.4 s | 126–250 |
| Build prompt | A.2 | 5 | 5 accepted | 12.0–14.5 s | 208–281 |
| Suggest fields | A.1 | 5 | 5 accepted | 9.3–10.2 s | 128–148 |
| Suggest fields | A.2 | 5 | 5 accepted | 9.3–11.6 s | 136–152 |

**No output was truncated:** the largest used 281 of the 1,024 tokens. The slowest job took 14.5 s of its 180 s.

**Other real runs in this task, recorded by the smokes:**

| Run | Builds | Suggests |
|---|---|---|
| `s15` at `f0a5f8d` (two runs), `799e1eb`, `12e8d35` and `adbedc5` | 10 accepted and 1 rejected, plus 3 cancelled by the test. The rejected output contained "confirmed requirement", which is internal text. One of the accepted is the paraphrase described below, which the current code rejects. | 5 accepted |
| `composer` at `12e8d35` | 1 accepted from the Prompt tab. The kept fork mechanism's run was `truncated` at 144 tokens: it runs in the native profile, without the job budget. | 1 accepted |
| Probes on the working tree | 2 accepted | A.4 accepted, A.3 `no_new`. That `no_new` was really two unusable sentence-long names; it was a classification defect, fixed so that it now reads `invalid`. |

The `f0a5f8d` log was overwritten by its rerun at the same commit. The first run's figures were read before that: Suggest accepted (144 tokens) and Build accepted (163 tokens).

**A check defect found this way, and fixed.** At `799e1eb`, one accepted Build paraphrased two drafting rules: "…provide the value empty for an open question. Do not mention this request or rules." The reproduction check missed it. The check now treats runs of five words from the drafting-only sentences as reproduction (`7b0a941`), and this output is a regression case. It was an implementation defect, not a model problem.

**Demonstration path:** not added. Well over half of the recorded real Build runs ended as `accepted` (all 10 of the 10 recorded runs), so the condition in handoff Section 6 is not met.

## Classification of the accepted outputs (my reading)

Categories: useful; weak; irrelevant; missing requirements; incorrect; unsupported content.

### Build prompt, A.1 ("Fix API validation")

| Run | Prompt (abridged) | Classification |
|---|---|---|
| 1 | "Fix API validation by ensuring compatibility with existing public behavior, adding regression tests, and limiting scope to minimal changes. Ensure output explains root causes when necessary." | **Weak; missing requirements.** It omits the objective, the support status of unsupported methods, and softens "explain root cause" to "when necessary". |
| 2 | "Fix the API validation to ensure that unsupported methods return the correct error message for all valid ones. …" | **Incorrect, unsupported content.** It invents error-message behaviour, which is self-contradictory. |
| 3 | "Fix API validation by ensuring compatibility … with minimal scope and output explaining the root cause." | **Weak; missing requirements.** The objective's substance is absent. |
| 4 | "Fix API validation … and explain the root cause of unsupported methods." | **Weak.** It restates the requirements and gives no guidance. |
| 5 | "… implementing minimal changes to support the scope of the task. Output should explain the root cause clearly." | **Weak.** It restates the requirements, and one phrase is garbled. |

**Compared with the reference A.1:** no run separates investigation from the fix, no run asks for verification results, and none says "the smallest necessary correction". The guidance kinds (B and C) that are the main value of Build are absent.

### Build prompt, A.2 ("Create clothes website")

| Run | Prompt (abridged) | Classification |
|---|---|---|
| 1 | "Create a clothing website for a 25–45 age group, targeting New York, USA, with a subscription model pricing and a social media campaign as a marketing strategy" | **Weak.** It keeps all four requirements but in one sentence, with no implication or guidance. |
| 2 | "Create a clothing website for 25–45 age group targeting locations in New York, USA, with a subscription model and social media marketing strategy implemented." | **Weak.** |
| 3 | "Create a clothes website that has location, target audience, pricing model, and marketing strategy set, with a subscription model and social media campaign …" | **Weak; missing requirements.** It names the fields instead of the location and age values. |
| 4 | "Create a clothes website for a 25–45 age group targeting New York, USA, with a subscription model and social media marketing strategy." | **Weak.** |
| 5 | "Create a clothing website that serves the 25–45 age group … with a subscription model, social media campaigns, and pricing model for subscription as a service." | **Weak.** One phrase is garbled. |

**Compared with the reference A.2:** no run presents the subscription offer as an implication, and none asks for an outline of pages before building. On the other hand, no run decided a technology stack or added features to the prompt: material decisions stayed out.

**Suggestions returned with Build, after deduplication:**

- **A.1:** mostly restated requirements ("Add regression tests") with another requirement as the value, plus feature ideas ("Add a logging system", "Update documentation"). **Irrelevant or unsupported**, but only as proposals.
- **A.2:** feature tasks with the literal value "empty", for example "Develop the checkout functionality" and "Design the homepage layout". **Weak.** They are kind D items in the right place (suggestions, not the prompt), but they are phrased as tasks, not decisions.
- **Deduplication:** in the earlier working-tree probe, every A.2 suggestion repeated an existing field and was dropped.

### Suggest fields

| Input | Proposals | Classification |
|---|---|---|
| A.1, runs 1–5 | Testability; Input validation; Error handling (×3 runs); Parameter validation; "Use of a debugger". Each has an example value such as "Implement error handling for unsupported methods." | **Weak.** Error handling restates the objective, input validation widens the scope, and "Use of a debugger" is irrelevant. |
| A.2, runs 1–5 | User profile; Product display; Design and layout; Product description; Design; Theme; User Interface; "Designing the website layout and functionality" and "User experience (UX) and performance", with the value "example". | **Weak or irrelevant:** generic and overlapping. None proposed what the reference A.3 does (business model, pages in scope, payments). |

- **Count:** every Suggest run returned exactly two proposals, the schema's minimum.
- **Values:** none was grounded, which is correct, because neither description states a value. Every example value stayed a placeholder.
- **Repeats:** no proposal repeated an existing field.

## Raw examples

**Build A.1, run 2** (classified incorrect):

```text
Fix the API validation to ensure that unsupported methods return the correct error message for all valid ones. Ensure compatibility with existing public behavior, add regression tests to support testing, make minimal changes, and explain the root cause of the issue in output format.
```

**Build A.2, run 3** (classified weak, missing requirements):

```text
Create a clothes website that has location, target audience, pricing model, and marketing strategy set, with a subscription model and social media campaign as the strategy.
```

**Suggest A.2, run 5:**

```json
{"name": "Designing the website layout and functionality", "value": "example", "basis": "example", "source": "none"}
```

## What this shows, and what it does not

- **The mechanism works:** every job runs privately, within its limits, and is classified. Only accepted output is applied, and suggestions never become fields on their own.
- **The lab model cannot show the value of Build prompt.** It restates, and sometimes garbles or invents. It never added the derived implications or execution guidance that the drafting text invites. Suggest fields proposes generic aspects.
- **These are model limits, not contract errors.** The drafting texts ask for the right things (Appendix B, refined); the outputs ignore them.
- **Revisions of the drafting text:** none was made in response to the lab model's behaviour, of the two the handoff allows. The texts are version 1.

**Intelligence quality validation deferred — capable model unavailable.**
