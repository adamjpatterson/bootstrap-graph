# Host API

> This document is agent-maintained and has not yet undergone human review. Human review is planned.

You can use the Host API to control an instance from another agent or application.
The GUI uses this same interface. HTTP requests let you read state and control
runs; a live event stream lets you follow changes without repeatedly polling.
You do not need to open a browser. A **run**, also called an **invocation**,
continues until it stops or pauses.

Begin by connecting to the server and selecting an instance. Review its
configuration, queue any input, and start a run. You can then watch its status,
inspect activity, or answer a question from the model.

The sections below follow that workflow. Every filesystem path refers to the
computer or container running the Host.

- [Connect](#connect)
- [Read state and records](#read-state-and-records)
- [Select, initialize, and configure](#select-initialize-and-configure)
- [Start, pause, and resume](#start-pause-and-resume)
- [Exchange messages](#exchange-messages)
- [Follow live activity](#follow-live-activity)
- [Python example](#python-example)
- [Errors](#errors)
- [Saved documents and cycle boundaries](#saved-documents-and-cycle-boundaries)

## Connect

```bash
bootstrap-graph --serve --json
```

The server prints one JSON object when it is ready:

```json
{"event":"server_started","url":"http://127.0.0.1:8080/TOKEN/","api_url":"http://127.0.0.1:8080/TOKEN/api/","token":"TOKEN","bind":"127.0.0.1","port":8080}
```

The actual port and token are chosen at startup unless you specify a port. Keep
this process running and use `api_url` as the base for the routes below. Protect
the URL and token: they grant access to the panel. You can add `--home PATH` to
select an instance at launch, or select one through the API. `--open` is optional.

For a container, you can specify `--bind 0.0.0.0 --port 8080` and publish that port.
Replace the URL's host and port with the published address, keeping its path.
Binding does not add TLS or user authentication; see [deployment](deployment.md).
Paths always refer to the Host's filesystem.

### Request headers

For every POST request, send:

- `Content-Type: application/json`
- `X-Bootstrap-Token: TOKEN`
- A JSON object body, at most 1 MB. Use `{}` when the route needs no fields.

For a request about the selected instance, also send `X-Bootstrap-Instance`.
Its value is the instance's absolute home path, with special characters encoded
for a URL; the [Python example](#python-example) uses `quote(home, safe="")`.

All clients share the server's selection. This header lets the Host reject your
request if another client selects a different instance before it arrives. Requests
without the header are still accepted, but new clients should include it.

The server runs at most one instance at a time.

GET requests need the token path in the URL, but not the `X-Bootstrap-Token`
header. If you send an `Origin` header, its scheme must be HTTP or HTTPS and its
hostname and port must match the `Host` header. On a loopback listener, `Host`
must also match the address printed by the server. Forwarded headers do not
change these checks.

## Read state and records

| Method and route | Input | Response |
| --- | --- | --- |
| `GET status` | Optional `after=SEQUENCE` query | Current panel snapshot; `after` filters its retained event list |
| `GET state` | Instance header recommended | Current graph and revision metadata as JSON; before the first run, the prepared starting graph |
| `GET inputs` | Instance header recommended | Starting-input draft, applied inputs, digest, validation, editability, instruction revisions, effective base, and read-only tool definitions |
| `GET config` | Instance header recommended | Configuration text, digest, form fields, input inventory, and readiness |
| `GET records` | Instance header recommended | Up to 30 invocation records, newest names first |
| `GET events` | `record=ABSOLUTE_PATH` query; instance header recommended | Latest 500 saved events from at most the last 2 MB of that invocation |
| `GET activity` | `record=ABSOLUTE_PATH`, optional `before=BYTE_OFFSET` and `failure=CATEGORY`; instance header recommended | Up to 500 matching lightweight events, complete-run failure counts, detail references and an earlier-page cursor |
| `GET event` | `record`, `offset`, `length`, `sha256` from a summary's detail reference; instance header recommended | The complete saved event, checked against its content hash; at most 16 MiB |
| `GET directories` | Optional `path=ABSOLUTE_PATH` query | Directory path, parent, child directories, and a `truncated` flag; at most 1,000 children |
| `GET graph` | Optional `home=ABSOLUTE_PATH` query | HTML graph explorer, rather than JSON |

A status snapshot contains these fields:

| Field | Meaning |
| --- | --- |
| `home`, `homes` | Selected home, or `null`, and homes opened during this server session |
| `active`, `exit_code` | Whether this panel has a running Host invocation, and its last CLI exit code |
| `revision` | Latest revision observed in this session's retained events, or `null` |
| `inputs_ready`, `configuration_revision` | Whether inputs are prepared, and an identifier used to detect input changes |
| `events`, `sequence` | Retained lightweight live event previews and latest sequence number; at most 1,000 previews. Full payloads are in the journal, not SSE snapshots. |
| `conversation` | Retained model messages, requests, and human inputs; at most 500 entries |
| `pending` | Current question, with `id`, `question`, and `typing`, or `null` |
| `queued`, `stopping`, `result` | Inbox size, whether a pause was requested, and last invocation result |
| `local` | Whether tools use the Host's account |
| `browse_root`, `browse_root_explicit` | Initial directory-browser root and whether it was explicitly selected |

### Read activity pages and full events

`GET activity` returns a page of short event summaries. It also returns:

| Field | How to use it |
| --- | --- |
| `events` | The summary rows on this page. |
| `has_older`, `before` | When `before` is non-null, pass it back to read the preceding page. Omit it to read the latest page. |
| `limit` | The page size. |
| `failure` | The selected failure filter, if any. |
| `failures` | Counts for the complete run, even when this page is filtered. |
| `outcome` | The latest saved stopped or paused status, independent of the filter. |

A summary is a short preview, not the complete event. To load the full event:

1. Check that the row's `detail.available` is true.
2. Take `offset`, `length`, and `sha256` from its `detail` object.
3. Send those fields and the selected `record` path to `GET event`.

The Host checks that the saved bytes still match the hash. If the event changed
or was removed, the request fails rather than returning a different event.

The full-event endpoint accepts events up to 16 MiB. Use the CLI
[inspection commands](reference.md#inspect-invocation-records) for larger events.
Malformed or oversized journal entries appear as explicit summary rows. An
unfinished last line is retried on the next read.

### Filter failures

Use `failure=rejected_responses`, `failure=command_failures`, or
`failure=api_failures`. Omit it for all events. Pages are selected after filtering,
so you can find matching events anywhere in the run. Unknown categories return
HTTP 400.

`failures.counts` always contains all three whole-run counts. These count recorded
failures, not incorrect task answers. A rejected response with several calls
counts once; duplicate command receipts do not inflate the command count. Failed
API attempts count even if a later retry succeeds.

If malformed or oversized entries prevent an exact count, `failures.complete` is
false and `unclassified_entries` gives the number skipped. The GUI marks those
counts with an asterisk. Inspect the journal when you need to resolve the gap.

These routes only read records; they never start or resume work. Use `activity`
for paginated summaries and full-event references. The `events` route returns a
recent slice of the raw journal, subject to its row and byte limits.

### Conversation, configuration, and run records

Conversation entries contain `role`, `text`, and `time`; message entries also
carry IDs, reply references, kinds, or delivery status where applicable. A queued
message has not yet reached the model. `human_message_delivered` records when it
is prepared for the next request, not a provider acknowledgement.
The Host saves accepted input in the conversation session.

`GET config` returns the configuration text together with the fields you need to
edit it and detect a conflicting save:

| Fields | Meaning |
| --- | --- |
| `exists`, `text`, `draft_text` | Whether a file exists, its current text, and the configuration draft. |
| `digest` | An identifier for the file contents you read. Send it back when saving so another client's edits are not overwritten. |
| `fields`, `values` | The form schema and current form values. |
| `inventory`, `ready`, `revision` | Available input files, readiness, and an identifier used to detect input changes. |
| `purpose_available`, `starting_purpose` | Whether initialization can set a purpose, and the original purpose text if it can be read unambiguously. |

An invalid configuration remains readable. `form_error` explains a parsing or
validation problem; `execution_error` explains why readable settings cannot run.
You can edit the TOML text directly or use `fields` and `values` to build a form.
Send the `digest` you received when saving. If it no longer matches, read the
configuration again and review the other client's changes before retrying.

`ready` describes the prepared input files. It does not confirm that the
configured API-key variable is set or that the provider can be reached. Those
checks happen when work starts or a model request is made.

The form schema gives `minimum` and `maximum` bounds for optional `temperature`
and `top_p` fields. A preview value of `null` removes a TOML setting; `0` keeps
an explicitly configured zero.

The inventory includes `instance.json`. A missing or unsupported manifest prevents
execution without hiding readable configuration or records. `starting_purpose`
comes from `q:Purpose` in `initial-graph.ttl`, not the active graph’s possibly
revised purpose. It is `null` when the text cannot be read unambiguously. The GUI
shows it in the read-only starting-purpose expander after initialization.

Each run record has `path`, `name`, `created_at`, `status`, `execution_policy`,
and `resumable`. `execution_policy` names the saved protocol; it may be `null` in
older records. `resumable` identifies a pause that may be continued; the Host still
checks it before resuming. A saved `running` status does not prove that a process
is still active. Use `GET status` for this server’s current activity, or the
[CLI inspection commands](reference.md#inspect-invocation-records) to examine records.

## Select, initialize, and configure

| POST route | JSON fields | Effect |
| --- | --- | --- |
| `select` | `home` | Select an existing directory |
| `create` | `parent`, `name` | Create and select one new child directory; it does not initialize inputs |
| `config/preview` | `text`, optional `values` | Validate TOML or apply form values in memory; return `text` and `values` without saving |
| `config` | `text`, `digest` | Validate and save configuration; return `ok` and the new `digest` |
| `init` | Optional `purpose`, `text`, `digest` | Prepare missing instance inputs; when providing text, use the digest from `GET config` |

The Host must be idle before you select, create, initialize, or save configuration.
`create` only makes the directory; `init` prepares the instance’s input files and
creates its `instance.json` manifest. Existing configuration is preserved. If you
have edited an existing configuration, save it before initializing missing inputs.

You can supply a starting purpose only before the starting graph exists.
`--worker-user ACCOUNT` preselects an account in new configuration drafts; it does
not replace an existing configuration's worker account. In a separate-user setup,
initialization creates any missing worker directories directly inside the
protected, root-owned instance home.

An already prepared directory needs a supported manifest. The Host does not
convert unversioned inputs or active state. See
[instance compatibility](reference.md#instance-compatibility).

Successful mutations return `{"ok":true}` unless a different response is listed.
After selecting or initializing, read `status` and `config` again to obtain the
current home, readiness, and digest.

For example, an agent can change sampling settings without editing TOML itself.
Read `GET config`, then send its `draft_text` as `text` to `POST config/preview`,
with this `values` object:

```json
{"temperature": 0.2, "top_p": null}
```

Save the returned `text` through `POST config` with the digest from `GET config`.
This example requests temperature `0.2` and removes an explicit top-p setting.
The same shared validation applies to form, TOML and API edits. Provider support
is checked when making a model request; see [sampling controls](reference.md#sampling-controls).

## Start, pause, and resume

| POST route | JSON fields | Effect |
| --- | --- | --- |
| `start` | `{}` | Start a new invocation from the current saved document |
| `start` | `resume`: absolute invocation-record path | Continue a supported paused run from its checkpoint |
| `stop` | `{}` | Request a pause after the current request and action finish |

A successful `start` response means the Host accepted the request. It does not
mean initialization or a model request succeeded. Follow `status` or the live
stream to learn whether the run is active, has paused, has finished, or needs an
answer. See [Errors](#errors) for interpreting the result.

Despite its name, `POST stop` requests a **pause**. The Host lets the current API
request and shell command finish; it does not cancel them. A pending question is
released with an `unavailable` result.

The Host checks `instance.json` before execution. It requires a supported format
and the `graph_tools_v1` protocol; a different package version alone does not make
an instance incompatible.

Choose Start to begin a new conversation from the current graph and System
instructions. Earlier conversation history, including previously delivered input,
is left behind. Choose Resume to continue a supported pause with its saved
conversation and instructions.

For Resume, supply a records path returned by this instance's `GET records`.
The Host checks the saved model, endpoint, worker account and paths, tools, and
exact graph source, including its base for relative links. It does not rerun
completed actions.

## Exchange messages

| POST route | JSON fields | Effect |
| --- | --- | --- |
| `message` | `text`, optional `reply_to` | Queue input; return `ok` and the queued `message`, including its ID |
| `answer` | `id`, `text` | Answer the current pending question |
| `typing` | `id` | Notify the Host that an answer is being composed; suspend that question's typing timeout |

Use `message` to queue input before or during a run. The Host saves queued input
in the conversation before the next model request, after any current action or
retry sequence finishes. Queuing a message while idle does not start a run.

To answer a waiting question, take its `id` from `status.pending` and send it to
`answer` with your text. If the question has expired, that ID is rejected. You
can instead queue a late reply with `message`, using the question's ID as `reply_to`.

Messages and answers are limited to 64 KB in UTF-8. Queued messages must be
nonempty, and the inbox holds at most 100 messages.

The model uses `send_message` to reply without waiting, and `request_message` to
ask and wait. Both work through this interface even when no browser is open.
The inbox, pending question, and live Conversation display belong to the server
process. **Input still waiting in the GUI inbox can be lost on shutdown.** Once
the execution Host accepts input for a request, it saves it before acknowledging
acceptance.

Answers appear in tool results. Accepted messages and answers become part of the
saved conversation; consolidation carries active Operator input forward. A new
Start leaves the earlier conversation behind. Pruning the graph does not remove
input from the conversation or its execution records.

## Follow live activity

`GET stream` returns `text/event-stream`. Each `snapshot` event contains a complete
retained panel snapshot in its `data` field, with an `id` identifying the server
session and snapshot version. Idle connections receive a heartbeat every 15
seconds. Standard EventSource clients reconnect automatically.

Treat each snapshot as a replacement for your local view of the panel. Every
connection begins with a fresh snapshot, including a reconnect that sends
`Last-Event-ID`. The stream does not replay every journal entry; use `activity`,
`event`, or the CLI inspection commands for saved execution details. Reconnecting
does not rerun commands or tools.
Closing a stream or browser does not stop execution. Slow or disconnected viewers
do not block the Host; the server accepts up to 16 simultaneous streams.

## Python example

This standard-library client selects a prepared instance, queues input, and starts
a new invocation. Set `BOOTSTRAP_URL` to the complete `url` from server discovery.

```python
import json
import os
from urllib.parse import quote, urlsplit
from urllib.request import Request, urlopen

url = os.environ["BOOTSTRAP_URL"]  # Includes the token path and trailing slash.
token = urlsplit(url).path.strip("/")
home = "/srv/bootstrap-graph/example"


def call(route, body=None, instance=True):
    headers = {"X-Bootstrap-Token": token}
    if instance:
        headers["X-Bootstrap-Instance"] = quote(home, safe="")
    data = None
    if body is not None:
        headers["Content-Type"] = "application/json"
        data = json.dumps(body).encode("utf-8")
    request = Request(url + "api/" + route, data=data, headers=headers)
    with urlopen(request, timeout=10) as response:
        return json.load(response)


call("select", {"home": home}, instance=False)
queued = call("message", {"text": "Review your next step and explain it."})
call("start", {})
print(queued["message"]["id"])
print(call("status"))  # Connect to stream to follow progress continuously.
```

## Errors

API errors return a non-success HTTP status and `{"error":"description"}`.
Invalid input, stale selections, configuration conflicts, and invalid current
state normally return 400. Unknown routes return 404, and an exhausted stream
capacity returns 503. `graph` instead renders errors as HTML for its iframe.
A successful `start` response means the request was accepted. Follow `GET status`
or the live stream until `active` becomes false, then inspect `exit_code` and
`result`. For a run started through this API, the common exit codes are:

| `exit_code` | Meaning |
| --- | --- |
| `0` | The model stopped or selected wait. Read `result` for its status and reason. |
| `2` | The Host paused. Read `result.reason` before deciding whether to Resume. |
| `1` | Startup or execution failed. Read the result and Host notices for details. |

If startup fails before the runtime produces an outcome, `result` can be `null`.
Read the `host_notice` entries in the status snapshot's `events` for the reason.
For example, a missing API-key variable is reported there even when no invocation
record has been created yet. Once a run has records, the activity and inspection
interfaces provide its saved evidence. Status events are a bounded live view, so
retain diagnostics you need before they fall outside that view.

Do not automatically retry `start` or other mutations after an uncertain
response; inspect status first.

## Saved documents and cycle boundaries

A **cycle** is a period of work between fresh-context boundaries. It can contain
many API calls and tool actions. Ordinary work stays in the same cycle;
consolidation finishes it and begins another. Stop and wait end the invocation
without requiring consolidation.

Ordinary model messages add Turtle statements. Tool calls and their results stay
in conversation history. Consolidation keeps the graph and active Operator input
while removing completed exchanges from the next request.

By default, model text is presented as assistant messages and ordinary Host text
as user messages. Tool calls and results keep their API-specific types and IDs.
Some providers also mark model messages as commentary or final output. The Host
preserves supported labels, but both kinds of public message must follow the
exchange contract. It checks the complete response before executing its one
permitted tool call.

Look for `exchange_commit` to identify a saved revision. A consolidation records
`cycle_finished` with `cause: "consolidate"` before starting the next cycle.
Near the input byte budget, the Host adds a consolidation notice to the saved
conversation. If retained state is still too large, the Host pauses with
`consolidation_size_limit`. It never chooses graph content to delete on the
model’s behalf.

Resume restores an eligible saved conversation after checking its source, base,
worker identity, model, endpoint, and supported format. It refuses uncertain or
pending transactions and never replays completed actions. Older records can still
be read, but this release does not execute or convert unsupported instances. See
[instance compatibility](reference.md#instance-compatibility).


## Starting inputs

`GET inputs?revision=SHA256` reads one immutable instruction bundle as
`{revision, inputs}` without selecting or applying it.

These operations back the Configuration expanders and the CLI `inputs` command.
Use `X-Bootstrap-Instance` and the normal mutation token/Origin protections.
`GET inputs` is read-only and does not initialize an instance or call a model.
It returns `inputs`, `installed`, `digest`, `initialized`, `editable`,
`initialization_pending`, `has_saved_draft`, `pending_changes`, `selected_revision`, `revisions`, `tools`,
`valid`, `errors`, `purpose`, and `effective_base`. A bundle contains `system`,
`contract`, `graph`, and `base_iri` text. The `installed` bundle is what is applied;
`inputs` may instead be an unfinished saved draft.

| POST route | JSON fields | Result |
| --- | --- | --- |
| `inputs/preview` | `inputs`, optional `purpose`, `include_graph` | In-memory validation and Purpose synchronization; valid `include_graph` requests add sandboxable `preview_html` |
| `inputs/validate` | Optional `inputs` | Validation of supplied inputs or the saved draft; no mutation |
| `inputs/save` | `inputs`, `digest` | Save a draft, including invalid Turtle; return inspection with validation errors |
| `inputs/reset` | `digest` | Save defaults as a draft; preserve an initialized starting graph |
| `inputs/discard` | `digest` | Discard the saved draft and inspect applied inputs |
| `inputs/initialize` | `digest`, optional `configuration` | Initialize from the validated saved draft; `configuration` is TOML, using normal runtime validation |
| `inputs/apply` | `digest` | Apply System and contract for the next Start, retaining prior revisions |
| `inputs/clone` | `digest`, `target`, optional `inputs` | Create a new directory containing only the selected input draft |

Mutations require an idle Host and take the instance lock. Digests come from the
latest input inspection or save result; they are different from configuration
TOML digests. A conflict requires reinspection and reconciliation. Validation
errors in a draft are returned as field-keyed `errors`, not repaired silently.
A saved invalid draft is a successful HTTP save with `valid: false`; it cannot be
applied or initialized. A rejected operation returns the usual HTTP error.

An initialized starting graph and its base are read-only. System and contract
changes take effect on the next Start; Resume retains its saved instructions.
Draft changes do not alter an executing model context. The initialized inputs
are preserved along with instruction revisions; run records identify the exact
instructions used. An edited contract cannot add tools or disable Host checks.

Cloning returns the new `home`, `source_home`, `initialized: false`, `copied`, and
`base_policy`. It does not select the target or copy runtime configuration, state,
workspace, messages or credentials. Existing targets are refused. Relative-link
bases are preserved; inspect them in the new draft before initializing it.
Initialization recovers its recorded input snapshot after interruption; inspect
and retry with the current digest. Never retry an uncertain clone blindly—inspect
its target first.

Explicit initialization or application of a revisioned bundle marks the instance
with format 5, so older Hosts cannot run it with stale instructions. Read-only
inspection does not update an older instance's format.
