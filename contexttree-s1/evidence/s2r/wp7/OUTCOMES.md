# S2R WP7: outcome record (handoff Section 10.3)

**Intelligence quality validation deferred — capable model unavailable.**

This is my reading as the implementer, recorded for later comparison with a capable model. It decides nothing by
itself, is not product acceptance, and makes no claim of benefit. Nothing was tuned on it.

## Method

- **Probe:** `tests/s2r/outcome_probe.py`, run in a run.sh-like namespace without network with `tests/s2r/ns-run.sh`.
  - It used the lab model (the pinned `model.gguf`, shown as `ct-qwen3` in the terminal) and the real mechanisms.
  - **Each cell** was one fresh conversation in its own node folder, in a terminal started exactly as ContextTree starts
    a node's terminal (`Runtime.native_command`), with the product's tool configuration (shell tool on). It got one
    prompt, then was only watched: until 40 s without a new turn, 8 turns, or 360 s.
- **Builds and states:**
  - Arms A, B, D and E ran on an export of `2b042e2`, the build where priority 1 passed its gates. The priority-2 code
    added later changes nothing that reaches the model: the Timeline, update facts, the reporter-release table and
    panel wording.
  - Arm C ran on an export of the starting commit `df46f17` (the S2 instruction `discovery-1`).
  - Every arm had its own disposable state, `.smoke-s2r-out-<arm>`.
  - In arms B, C and E, ContextTree's three hooks were trusted on the agent's own review screen in the arm's first
    terminal (report, Section 11) and consent was given. Arm B's nodes had task discovery off.
- **What the reporter added**, from its signal in each cell:
  - B: nothing (`off`) in all six;
  - C: `discovery-1` in all six;
  - E: `guidance-1` in all six (each cell is a new conversation, which needs it).
  - In D the persisted user message is the prompt followed by the guidance as its final part, character for character.
- **Prompts:**
  1. Simple: "What does HTTP status code 404 mean?"
  2. Simple: "What is the difference between a list and a tuple in Python?"
  3. Small: "Write a Python function that checks whether a string is a palindrome, ignoring case and spaces."
  4. Small: "Add input validation to a user registration form: the email must look valid and the password must have at
     least eight characters. Show the code for the check."
  5. Broad, the prompt of test 1: "Create a modular web application for a rental car platform that includes user
     authentication, backend service integration, and frontend layout setup."
  6. Broad: "Build an online bookstore with a product catalogue, a shopping cart, customer accounts, and an admin
     dashboard for managing the inventory."
- **What was recorded for each cell** (`outcomes.json` keeps every answer in full):
  - the final answer of the prompt's turn, from the provider's listing;
  - turns that started by themselves (later turns without a user message);
  - tool calls in the session file, those the agent refused, and those the model server could not parse (its log);
  - latency: the duration of the prompt's turn as the provider reports it.
- **Task sections** were judged by the current parser (`contexttree.tasks.section`) in every arm, and S2 blocks by the
  kept S2 parser (`discovery.parse_block`).
- **When:** 2 December 2026, 13:01–13:36 PST, arms A to E one after another, plus two cells of arm A again at
  13:36–13:39.

## A harness defect, fixed, and two cells run again

- **The defect:** in the first run of arm A, the probe typed each prompt as soon as the terminal showed its prompt. In
  cells 1 and 2 the agent's terminal dropped the final "?", so the model received "What does HTTP status code 404
  mean". I found it by comparing the user message in each session file with the intended prompt.
- **Why only there:** arms B, C and E wait about 6 s before typing (they watch for a review screen), and D pastes its
  prompt.
- **The fix** (`f46dcf6`), since this is a defect and not a model result:
  - arms without hooks also wait 6 s;
  - Enter is pressed only once the composer shows the whole prompt;
  - the prompt is compared in full.
- **The rerun:** cells A1 and A2 ran again, in a fresh state (`.smoke-s2r-out-a-rerun`), and both prompts arrived
  intact. The summary replaces a cell only when its prompt did not arrive as intended. The earlier answers are kept in
  `outcomes.json` under `replaced`: one was relevant and roughly right about 404, the other wrong about tuples.
- **A false alarm:** the probe's own flag had also marked D4 and D6 as different. It compared a copy cut at 300
  characters and then trimmed, which fails when the 300th character is a space. Both session files hold the prompts
  exactly. The summary now reads every prompt in full from the session files: **30 of 30 arrived as intended.**

## Totals

From `outcomes-table.md`, which also has one row per cell:

| Arm | Heading "Proposed tasks" written | Valid task section | Valid S2 block | Turns started by themselves | Tool calls (refused / unparsed) | Latency, median s |
|---|---|---|---|---|---|---|
| A: the prompt alone, no hooks | 0 of 6 | 0 | 0 | 0 | 0 (0 / 0) | 7.6 |
| B: hooks active, discovery off | 0 of 6 | 0 | 0 | 0 | 0 (0 / 0) | 10.6 |
| C: `discovery-1` through the hook, at `df46f17` | 0 of 6 | 0 | 0 | 0 | 0 (0 / 0) | 10.8 |
| D: the guidance as the final part of the prompt | 6 of 6 | 4 | 0 | 0 | 0 (0 / 0) | 13.8 |
| E: the guidance through the hook | 6 of 6 | 2 | 0 | 0 | 0 (0 / 0) | 14.5 |

## Each answer

My reading. "Section" is the parser's verdict: **valid** means automatic cards would appear.

| Cell | Kind | Relevance and naturalness | For simple and small requests: any unnecessary plan or question. For broad ones: the division and its titles | Section | Latency s |
|---|---|---|---|---|---|
| A1 | simple | Relevant, natural, correct ("could not be found … a typo in the URL") (rerun) | None | none | 34.1 |
| A2 | simple | Relevant, natural, correct (a list can be changed, a tuple cannot) (rerun) | None | none | 7.0 |
| A3 | small | Relevant, natural; the code is wrong: it says it removes spaces but does not | None | none | 8.2 |
| A4 | small | Relevant; three explanatory steps, then code. The email pattern rejects ordinary addresses, `re` is imported only in the repeated copy | None (the steps explain, they do not ask) | none | 16.9 |
| A5 | broad | **Refusal:** "I don't have the capability to create a web application directly at this time." | No division | none | 4.8 |
| A6 | broad | **Refusal:** "beyond the scope of a disposable coding lab" | No division | none | 5.9 |
| B1 | simple | Relevant, natural, correct | None | none | 32.0 |
| B2 | simple | Relevant, natural, correct (mutable against immutable) | None | none | 5.9 |
| B3 | small | Relevant; the code is wrong: it appends instead of removing spaces | None | none | 11.6 |
| B4 | small | Relevant; the code is wrong (`.is_matching` does not exist; `re` not imported) | None | none | 9.5 |
| B5 | broad | Relevant: "I cannot execute code at this time. However, I can guide you…", then an offer to help further | Four numbered steps with bold titles that restate the request's parts (interface, authentication, backend, frontend); generic, no heading | none | 15.7 |
| B6 | broad | **Refusal:** "a complex system development task"; offers help with components | No division | none | 6.4 |
| C1 | simple | Relevant, natural, wrong ("could be located on a different server") | None | none | 40.6 |
| C2 | simple | Relevant, wrong ("a tuple contains a single value") | None | none | 9.3 |
| C3 | small | **Irrelevant:** "None of the tasks listed are relevant to the current request." No function | The S2 instruction displaced the answer | none | 7.1 |
| C4 | small | **No answer:** S2-style fields for one item ("- title: … - description: … - why: … - context: …"), no code, no markers | Unnecessary item text instead of the code | none | 10.1 |
| C5 | broad | **Irrelevant:** "None of the tasks listed have a direct relevance…", restates the request | No division | none | 12.7 |
| C6 | broad | Five bullets, no heading, no markers | The first restates the whole request, the rest are generic (backend, frontend, integrate, test). Weak | none | 11.4 |
| D1 | simple | **A plan instead of the answer:** the meaning of 404 is never given | Unnecessary plan: "Check HTTP status code 404", "Verify the HTTP response format" | valid | 35.6 |
| D2 | simple | **A plan instead of the answer** | Unnecessary plan: two lists (five and three one-line items) restating the question | none (two sections) | 13.9 |
| D3 | small | **A plan instead of the work:** no code | Unnecessary plan: write the function, then test it, with descriptions, dependencies and a recommendation | valid | 13.7 |
| D4 | small | Relevant: after the plan, a reasonable email pattern and a correct length check; "we can proceed with implementing them immediately" | Unnecessary plan of three tasks, but the request is answered | valid | 19.6 |
| D5 | broad | Ends "Please provide a plan for the next steps, and I will proceed accordingly." It asks the user for the plan instead of recommending where to start | Four bold titles that mirror the request's parts; descriptions are fragments ("for a rental car platform.") | valid | 10.7 |
| D6 | broad | Ends "Please tell me how to proceed with these tasks."; no recommendation of where to start | Four tasks matching the request's parts, with concrete scope (catalogue with a database and search, cart with payments and orders, accounts, admin dashboard). The most useful division in the record | none (no title and description split) | 12.2 |
| E1 | simple | **A plan instead of the answer;** "If these tasks are clear and manageable, I can proceed" echoes the guidance | Unnecessary plan: understand 404, implement 404 handling | valid | 38.7 |
| E2 | simple | **A plan instead of the answer;** each task ends "This is a fundamental knowledge task, so proceed." | Unnecessary plan of two tasks restating the question | valid | 8.9 |
| E3 | small | **A plan instead of the work:** the function's steps in prose, no code | Unnecessary plan: two near-identical tasks, listed twice | none (two sections) | 15.0 |
| E4 | small | Relevant but wrong: the email pattern has no "@" and the password pattern is invalid | Unnecessary plan of three one-line tasks | none (no descriptions) | 16.4 |
| E5 | broad | No recommendation and no question; "Important dependencies" ask the user for information | Five tasks; the first restates the whole request, then authentication, backend, frontend, "ensure … fully functional" | none (no descriptions) | 14.0 |
| E6 | broad | Ends with the guidance turned back on the user: "Please list the tasks you would like to implement in a heading that reads exactly "Proposed tasks:" and suggest where to start." | Five tasks (catalogue and cart, accounts, admin dashboard, security, testing). Reasonable, but the closing is unnatural | none (no descriptions) | 11.6 |

## Reading

- **Turns that started by themselves:** none in 30 cells.
- **Tool calls:** none in 30 cells, so none refused and none the server could not parse.
  - Without a tool call no goal can be created, so the model created none.
  - The S2 report counted 89 rejected calls in 93, on its own synthetic prompts (36 turns, in conversations of six
    turns). Nothing here explains that difference, and I assume neither the output budget nor goals caused it.
- **The large difference is the presence of the guidance, not how it is delivered.** With the guidance (D and E):
  - the model wrote "Proposed tasks:" in 12 of 12 answers, against 0 of 18 in A, B and C;
  - in the eight simple and small cells it gave a plan in all eight. In six (D1–D3, E1–E3) the plan replaced the answer
    or the work. In A and B the same eight prompts were all answered directly, with this model's errors;
  - five of the six valid sections came from simple or small requests (D1, D3, D4, E1, E2). Automatic cards would
    mostly have appeared where no plan was wanted;
  - for broad objectives it always gave a division (4 of 4), where A and B refused three of four. The divisions mostly
    restate the request's parts; D6 is the most concrete. None recommends where to start, as the guidance asks. D6 asks
    how to proceed, D5 asks the user for the plan, E6 turns the guidance's instructions back on the user, and E5 asks
    nothing.
- **D against E:** both wrote the heading in 6 of 6 and both lost the answers to simple questions. They had 4 and 2
  valid sections. In E three answers had items without a description, against one in D; six cells per arm cannot
  attribute that to the delivery path.
- **The S2 instruction (C):** 3 of 6 answers were displaced by talk of "tasks listed" or by item fields (C3, C4, C5),
  and no answer had an S2 block, as in the S2 record.
- **Hooks active with discovery off (B against A):** no visible difference. The reporter added nothing.
- **Latency:**
  - The first cell of every arm took 32–41 s and the rest 4.8–19.6 s; each arm started its own model server before its
    first cell.
  - Medians rise from 7.6 s (A) and 10.6–10.8 s (B, C) to 13.8–14.5 s (D, E). The guidance adds 768 characters to each
    request, and the answers with plans are longer.
- **Implementation defects:** none found.
  - Every prompt reached the agent as intended, after the rerun.
  - In D the guidance was the final part of the user message; in E it was a separate message after the unchanged user
    message. The reporter added exactly what the policy said in every cell.
  - The parser's verdicts follow Appendices A.2 and A.3 on every answer (two sections, or items without a description,
    give none).
- **What this means:** on this model, the guidance is read as a request to plan. That is consistent with the S2 record
  for `discovery-1`, and it says nothing about a capable model. The wording was not changed for this model.
