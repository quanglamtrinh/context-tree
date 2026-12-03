# Real outputs of Suggest fields and Build prompt on the lab model (CW Section 8.3)

Recorded, not accepted. **Intelligence quality validation deferred — capable model unavailable.** The instructions
(`suggest-instruction-3`, `build-instruction-2`) were not tuned for this model. Each output comes from a gate at
`db14563`. Every job ran as a fresh private session that left nothing behind, and every output was classified as
accepted. The values below are as the model wrote them, read back from each gate's disposable state.

## Suggest fields

| Gate, node | Objective / intent | Suggestions (name = proposed value) | Names fit the task? Values useful? |
|---|---|---|---|
| `cw`, CW Addresses, run 1 | Validate shipping addresses / a five-digit postcode check | `postcode_length` = "5 digits"; `postcode_format`, `postcode_validation`, `postcode_digits` = "alnum5" | Names fit the request but overlap; "5 digits" is useful, "alnum5" contradicts the request |
| `cw`, CW Addresses, run 2 (after one was added) | the same | `test_cases` = "test cases"; `expected_behavior` = "exact five digits"; `verification_criteria` = "must be five digits" | Names fit a check to be verified; values restate the request, "test cases" is empty of content |
| `composer`, Chess website | Plan the site as subtasks, no code / none | `feature_name` … `feature_name_5`, each a new feature ("track user preferences", "calculate the best chess moves" …) | No: numbered generic names, and the values add features nobody asked for |
| `s2`, S2 Discovery | none / "Write a short greeting function." | `s2_discovery`, `s2_greeting`, `s2_reproduction`, `s2_evidence`, `s2_verification`, each with its own name as value | No: the names copy the node's title and the instruction's examples; the values carry nothing |

## Build prompt

| Gate, node | Built prompt | One line |
|---|---|---|
| `cw`, CW Addresses (intent and two added fields) | "Add a function that checks that a postcode has exactly five digits, with a short docstring. The function should include unit tests for valid and invalid postcodes." | Coherent; keeps the intent and the user's own field. The added field "5 digits (as I need it)" is implied, not stated |
| `composer`, Chess website (no intent, no turn of its own: the objective is the request) | "Plan the chess website as short subtasks. Do not write code." | The request repeated; adds nothing |
| `s2`, S2 Discovery (intent only) | "Write a short greeting function." | The intent repeated; adds nothing |

The agent's answer to the built `cw` prompt (`screens/cw-after-restart.png`) wrote a five-character check whose own
tests contradict it ("AB123" expected valid). That is the lab model, not ContextTree: the prompt it received asked for
five digits.
