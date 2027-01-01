# Tools and shared execution

[Maintenance](../MAINTENANCE.md) · [Tools guide](../../docs/tools.md)

Use `tests/test_execution.py` to check execution and recovery.

## Tools

Tool calls/results retain provider types, IDs and opaque continuation items.
Turtle comments are inert regardless of their wording; only registered calls
execute or establish execution outcomes. Only ordinary text is role-mapped; surviving graph assertions preserve their
Host-recorded source origins through consolidation. All completed public messages
validate atomically with the optional single call. Commit graph edits before
external actions; keep CAS and durable phases. Never replay an uncertain external
claim. Tool inbox acceptance must persist before acknowledgement. Exact retry
requests defer incoming messages and count every attempt. Resume binds endpoint,
model, worker paths/identity, ledger, instructions, roles and saved graph. Closed
exchanges live under invocation records and follow normal record retention.

The provider adapter registers `shell`, `edit_graph`, `send_message` and
`request_message` as custom tools. The strict function tools are `consolidate`,
`stop` and `wait`. Keep the exchange contract and budget notice in
`templates/exchange-contract.md` and `templates/consolidation-request.md`.
Model-facing tool descriptions live in `templates/tools/<name>.md`. Keep names,
input formats, schemas, and dispatch in Python. The explicit registry loads only
packaged files, with no discovery or working-directory overrides. Load the full
set once when constructing the invocation adapter; use defensive copies for
requests and session metadata. Missing, unreadable, empty, or NUL-containing
descriptions must fail before model requests or tool effects. Keep the saved
session comparison against that same snapshot; do not reread templates per call.
Sends are independent messages. Do not infer reply IDs from prose.

### Interrupted actions

Follow `Runtime.advance` in `execution.py`. Validate pending
identity and graph state before acting. A process exit alone cannot tell
you whether a shell command ran or a message reached the Operator.

| Saved phase | What the Host can do |
| --- | --- |
| `prepared` | Check the bound revision and validate the whole submission before accepting an edit. |
| `committing_graph` | Reconcile the durable intent against worker state before proceeding. |
| `graph_committed` | Recheck the saved revision. Persist the external action claim before dispatch. |
| `executing` | If no outcome was saved, raise `UncertainExecution`. Never repeat the action to discover its result. |
| `outcome` | Finish from the recorded result without dispatching the action again. |

Exercise both successful resume and interrupted claims with
`IntegrationTests` and `FaultTests` in `tests/test_execution.py`.

Completed session state and its journal publication are committed together. The
publication stores the original journal, a byte offset, and stable event IDs.
Append missing events once, then clear the publication durably. Recovery publishes
to the original journal without invoking its old UI callbacks or executing tools.
Scan only the recorded suffix for matching events. Missing, truncated, partial,
or conflicting evidence must stop recovery without altering the evidence.
Use `tests/test_recovery.py` for interruptions before and during publication,
failure-count agreement, malformed records and streaming Resume lookup.

## Requests, retries and diagnostics

Build each API body directly from the actual conversation through the adapter’s
`prepare_request`, journal it as `api_request.request`, then pass that same body
to `respond_request`. Do not
reconstruct a logging-only payload or include transport credentials or headers.

Rate-limit every model request. SDK retries
remain disabled. Host retries must count every attempt toward both call limits,
respect minimum spacing and Retry-After, preserve the request, and never replay
completed tools. Log classifications, delays, and bounded structured provider fields through
`diagnostics.py`; never log raw SDK exception text, HTTP headers, or whole error
bodies. Redact known credentials before truncation and keep retry classification
independent of diagnostics.
Allowances reset per invocation. Persist journal events before
notifying progress observers; console output must not change execution or resume
behavior when its output stream closes. `--verbose` selects live events; `--json`
selects machine-readable stdout. JSON events must match saved events without
truncation; the final console-only `result` event must not change journal format.
Keep standalone model prose and human prompts out of JSON stdout. Plain `--json` prints only
the final result. Preserve default output when neither flag is supplied.

Keep `docs/reference.md#activity-events` aligned with emitted journal event names,
fields, and triggers. Distinguish saved journal events from live GUI notices and
console-only summaries.

## Human messaging invariants

The Host offers `request_message` and `send_message` actions. Do not rewrite
Operator inputs or developed graphs when upgrading. The default `human.ask_human` callback is non-interactive: return `unavailable`
without terminal access, regardless of TTY status or output flags. GUI and
headless API runs inject the Interaction callbacks; preserve their waiting,
typing, and messaging behavior. Do not restore terminal prompting in direct runs.

Save queued input in the conversation before acknowledging delivery.
Sends do not set a reply reference.
Use the saved session’s delivered IDs to avoid duplicate input after recovery.
The model must preserve its own references in the graph. Do not replay old messages
or silently migrate unrelated Host records into model context.

Persist and fsync `message_sent` before UI/console delivery. Acceptance means
Host-recorded, not human-read. Preserve its durable acknowledgement in the normal
checkpoint before another request. Resume must not replay completed sends; keep
uncertain before-API or interrupted checkpoints ineligible for automatic replay.
Neither communication action issues an inner API call. Save its actual result
before the next model request.
Unsupported invocation records can be inspected but must not be executed.

The main composer answers a pending request. Stale submissions keep their draft;
a later submission can queue it with a request reference. Queued input while idle
must not launch an invocation. Distinguish explicit messages from ordinary public
commentary without hiding either. Keep JSON stdout free of standalone sent prose.

## CLI inspection and API clients

Keep `runs`, `summary`, and `events` read-only and independent of Executor, API
credentials, and execution-configuration validation. Explicit `--log-dir` must
allow inspection even with malformed runtime.toml. Match provider IDs together with
cycle numbers; do not infer API purpose from adjacency. Preserve full payloads.
Use `record.json.instance_home` for shared-log ownership; the home’s own records
directory also accepts unknown legacy or relocated records. GUI readers remain bounded.

Keep command-specific help and structured `--json` errors aligned with
`docs/reference.md`. `--serve --json` prints one connection descriptor on stdout;
other server diagnostics must not corrupt it. Maintain `docs/api.md` alongside
HTTP/SSE routes. `api/state` uses the same Executor boundary as the viewer. A
queued-message acknowledgement is not delivery to the model and never starts a run.

Execution and inspection must share records-path resolution: default to
`<home>/records`; resolve a configured relative `log_dir` beside its selected
configuration. Preserve repeated `--event` / `--tool` values across root and
subcommand parsers. Tool filters correlate human reply IDs and delivery notices
as well as provider call IDs. Do not report unreadable or non-directory record
paths as empty histories. Include pipeline-friendly examples in the reference.
