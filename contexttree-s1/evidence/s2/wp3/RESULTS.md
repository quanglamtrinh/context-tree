# S2 WP3: the provider's hooks on the pinned runtime (native probe)

**Probe and namespace:** `tests/s2/hook_probe.py`, run with `tests/s2/ns-run.sh`. The run-sh-like namespace had a disposable state and no display. The TUI ran under tmux.

**Code under test:** `contexttree` from commit `32e78f0`, with the probe from `2888fd3`.

**Record:** `hook-probe-32e78f0.json`, with every result and the transcript. The raw log is in the ignored `evidence/s2/raw/wp3/`.

**Fixture keystrokes on a provider screen:** sent only to TUIs this probe started, in the disposable profile, on the provider's hook review screen and hook browser. Before each decision, the provider's own listing showed exactly ContextTree's three hooks, by count and command. Other dialogs stop the probe, and none appeared. The TUIs ran with the shell tool switched off; the one approval request (in an App Server test session) was left unanswered.

| Question | Observed |
|---|---|
| What the provider lists after Install | Exactly the three commands, `untrusted`, `enabled`, source `/profile/codex/hooks.json`. Install twice: the second call changed nothing. |
| Listing in an App Server started with hooks off | **Nothing (0 hooks).** The provider lists hooks only where they are enabled. ContextTree therefore lists them from a dedicated process that keeps hooks enabled but whose client sends only `initialize` and `hooks/list`. It can never start, resume or fork a session, and it has no terminal identity or reporter mount. |
| The review screen | "Hooks need review / 3 hooks are new or changed. / Hooks can run outside the sandbox after you trust them." Options: "1. Review hooks / 2. Trust all and continue / 3. Continue without trusting (hooks won't run)". **It appears a few seconds after the TUI has drawn its prompt.** |
| Declined ("Continue without trusting") | No reporter ran (0 signals) during a full turn. The hooks stayed `untrusted`. |
| Later starts after a decline (handoff Section 5.4) | **The review screen appears again at every start, for a resumed and for a new conversation.** The provider wrote no decline record. |
| Trust | Chosen on the review screen ("Trust all and continue"). The provider wrote three `[hooks.state."/profile/codex/hooks.json:<event>:0:0"] trusted_hash` records into `config.toml`; ContextTree wrote none. Status: active. No review screen at the next start. |
| Signals after trust | `session_started` (start `resumed`), `prompt_submitted`, `turn_stopped`, all with the terminal identity. **The hook's turn ID equals the turn ID in persisted history.** No prompt text in any signal file. |
| Context added | A separate developer message right after the user's message, which is unchanged. The lab model then repeated that text as its answer. The applied state recorded: applied, full, the policy's version and epoch. |
| ContextTree's configuration update (WP2) | The trust records were kept byte for byte, and no review was asked for after the update. |
| Script content changed, same command (handoff Section 5.4) | **No new review.** The provider's trust covers the hook definition (the command and its settings), not the content of the script it runs. A ContextTree update that changes `reporter.py` but not the command is not reviewed again. |
| Environment value set at terminal launch (handoff Section 5.4) | **Received.** The reporter saw a variable added to the agent's launch environment. Its variables were `CODEX_HOME, HOME, LANG, PATH, PWD, SHELL, SHLVL, TERM, XDG_CONFIG_HOME` and that one. ContextTree still identifies terminals by a mounted policy folder, not by the environment. |
| A reporter that times out, or fails | Turns completed in 12.7 s and 3.4 s, against 3.3 s with the real reporter. The timing-out script ran for its 3-second limit at each of the three events. A failing script that exits 2 (the provider's blocking code) is neutralised by `|| true`. |
| App Server session, hooks off | No signal. (That turn raised an approval request, left unanswered; the turn was interrupted.) |
| App Server session, hooks on but no terminal mounts | No signal, and the turn completed: the reporter cannot start there, and `|| true` keeps that harmless. |
| A drafting job (Suggest fields) | No signal (its process runs with hooks off, in the private profile, which has no hook file). |
