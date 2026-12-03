# WP1 runtime probe (read-only, task S1)

`tests/s1/probe_ns.sh .smoke-validation-zBxMjUhe python3 /probe/probe_rpc.py '<calls>'` against the provider
profile of the WP0 baseline full smoke (disposable, offline namespace). Only list/read methods are allowed by
the probe. Observed on the pinned runtime (0.172.0):

| Call | Result |
|---|---|
| session listing by `includedThreadIds` | returns the session when it exists; an empty list for an unknown ID |
| session listing with a list of working directories | supported; returns sessions of both folders |
| session listing | does not report fork provenance (`forkedFromId` null); the per-session read does |
| per-turn item listing with a turn filter | returns `{turnId, item}` entries for that turn; unknown turn: empty list, no error |
| history or session read of a missing session | error "thread not loaded: <id>" (ambiguous); resolved with the listing above |
| summary items view | contains user and agent messages (not used; S1 reads the full view) |

The preview text of a fork differs between listing modes (first own message vs first inherited message);
ContextTree shows it only as an identifying hint for candidates.
