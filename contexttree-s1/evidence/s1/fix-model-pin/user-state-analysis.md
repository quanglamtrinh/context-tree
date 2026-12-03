# Reported HTTP 400: analysis of the user's S1 state (read only)

The user reported this error on every prompt:

```
{"error":{"code":400,"message":"Cannot determine type of 'item'","type":"invalid_request_error"}}
```

Source: `~/contexttree-lab/contexttree-s1/.lab-state/provider/codex/`. Only logs and metadata were read; nothing was changed, and the prompt texts are not copied here.

**Codex log** (`logs_2.sqlite`, opened read-only). Times are UTC on 2026-12-01; PST is UTC−8.

| UTC | Log line | Meaning |
|---|---|---|
| 17:58:46 | `codex_tui::app::model_defaults  Selected model: gpt-5.6-luna, Selected effort: medium` | Model chosen in the TUI's `/model` list |
| 17:59:25 | `codex_tui::app::model_defaults  Selected model: gpt-6-luna, Selected effort: medium` | Model chosen in the TUI's `/model` list |
| 17:59:57 | Conversation `01a232c3-6ad5-78e3-94cc-4781b53f4f77` is created on `gpt-6-luna` | The saved choice is used for the new conversation |
| 18:02:16, 18:02:22 | `POST http://127.0.0.1:39379/v1/responses` (the bridge) returns `400 Bad Request` from `server: llama.cpp`, with `Turn error: {"error":{"code":400,"message":"Cannot determine type of 'item'",...}}` | Both attempts fail |
| 22:34:40, 22:35:02 | After ContextTree was restarted, `thread/resume` logs `Configuring session: model=gpt-6-luna` | ContextTree rewrote `config.toml` with `model = "ct-qwen3"` at 22:34:39, but resume keeps the conversation's model |

Two side notes on the log:

- At 18:02:16 a helper thread (`01a232c5-8b77…`, approval `never`, never persisted) also ran on `gpt-6-luna` and got the same 400. Side requests follow the conversation's model.
- No other request to a model appears in the log.

**The conversation's rollout:**

- **Turn context:** `model gpt-6-luna`, `effort medium`; `collaboration_mode.settings` holds the same model and effort.
- **History item 3:** type `additional_tools`, role `developer`, with tool namespaces `functions` and `clock`. Codex replays it with every later request.

**Codex 0.172.0's bundled model catalog** (read from the binary):

- **The picker's source:** 14 OpenAI models. With no network and no catalog for the local provider, `/model` lists these.
- **The two chosen models:** `gpt-6-luna` and `gpt-5.6-luna` both have `tool_mode: code_mode_only` and `use_responses_lite: true`. Their tools therefore travel as an in-band `additional_tools` input item.
- **What llama.cpp does with it:** its Responses converter does not know the item and answers 400, "Cannot determine type of 'item'".

**Cause chain:**

1. A model the offline lab cannot run was picked with `/model`.
2. Codex saved that model in the profile and in the conversation.
3. Resume keeps the conversation's model.
4. The model's `additional_tools` item stays in the history and is replayed.
