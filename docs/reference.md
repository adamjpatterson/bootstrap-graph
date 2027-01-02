# Operator reference

> This document is agent-maintained and has not yet undergone human review. Human review is planned.

Use this reference when you need a command, a setting, or an explanation of what
happened during a run. For installation and a first run, start with the
[README](../README.md#try-it). Examples assume Linux, an installed Bootstrap Graph,
and Bash for shell tools.

You do not need to read this document from beginning to end:

- **Using the browser?** Start with [Control panel](#control-panel).
- **Investigating a run?** Look up its [Activity events](#activity-events), or use
  the [record-inspection commands](#inspect-invocation-records).
- **Changing settings?** See [Configuration](#configuration).
- **Using tools?** See the [tools guide](tools.md).

These terms recur throughout the reference:

| Term | Meaning |
| --- | --- |
| **Invocation** | One execution of `bootstrap-graph run`, until it stops or pauses. |
| **Cycle** | A period of work starting from the retained graph. Consolidation begins a new cycle; one invocation can contain several. |
| **Revision** | A saved version of the graph. |
| **Checkpoint** | Saved instructions, conversation, and execution state used to resume a run. |

Each invocation has its own execution records. Graph revisions contain the saved
Turtle; conversation history also includes tool calls, results, and external input.
Saving one does not mean the other has been added to the graph.

## Contents

- [Control panel](#control-panel)
- [Host API](api.md)
- [Activity events](#activity-events)
- [Commands](#commands)
- [Command-line arguments](#command-line-arguments)
- [Configuration](#configuration)
- [Execution behavior](#execution-behavior)

## Control panel

```bash
bootstrap-graph --serve --open
```

The server listens on `127.0.0.1` and chooses an available port by default.
`--open` also opens your browser; without it, the server prints its address and
waits for connections. You can select a fixed port with `--port` and a listening
IP address with `--bind`. Both IPv4 and IPv6 addresses are supported. The printed
URL includes a random access token; use the full URL when opening the panel.

```bash
bootstrap-graph --serve --bind 0.0.0.0 --port 8080
```

This listens on all IPv4 interfaces, which is useful inside a container. Publish
the container port to your computer’s loopback interface, for example with
`-p 127.0.0.1:8080:8080` in your container launcher. Replace the printed URL’s host
and port with the published address, keeping its token path. The server does not
supply TLS or user authentication; deployments that need them can use a reverse
proxy. Requests must pass the Host and Origin checks described in the
[API guide](api.md#request-headers). Forwarded headers do not override those checks.

Instance paths refer to the filesystem where the Host runs. For containers, mount
a persistent directory for instances and browse to that mount in the panel.
`--home PATH` optionally selects a directory at launch. Without it, the panel
shows a welcome view and does not create or select an instance.

If you start the panel as a non-root user, tools run with your account's
permissions. If you start it as root, each instance needs a configured non-root
`worker_user`. The same rules apply to CLI runs. `--local` explicitly selects
your own account and refuses to run worker operations as root.

Launching the panel does not set up separate accounts or repair filesystem
permissions. Use the [deployment guide](deployment.md) to prepare that boundary.

For programmatic clients, `bootstrap-graph --serve --json` prints the connection
URL, API base URL, token, listening address, and port as one JSON object. See the
[Host API reference](api.md) for HTTP routes, message handling, and SSE snapshots.

When the Host runs as root, `--worker-user ACCOUNT` can preselect the worker
account in Configuration for new instances. For example:

```bash
bootstrap-graph --serve --worker-user bootstrap-worker --open
```

The account must already exist when you initialize or run an instance. Existing
configuration files keep their own worker setting. This option cannot be combined
with local execution. The [container deployment](deployment.md#containers) supplies
that account and sets this server default.

### Layout and resizing

The panel has three columns: the **Instance sidebar** on the left, the **main
workspace** in the center, and the **Conversation sidebar** on the right. The
Instance sidebar keeps the selected instance and status near the top, with
Start/Pause/Resume controls at the bottom. They stay visible while you scroll the
instance settings. Conversation stays visible while you switch between Graph,
Configuration, and Activity.

Drag a divider to change column widths, or use Tab to focus it and then press the
arrow keys. Home and End select its minimum and maximum usable widths. Each
sidebar has a collapse button; a collapsed Conversation sidebar still indicates
when a question is waiting. On narrow windows, sidebars collapse automatically
and open over the workspace when needed. Layout preferences are stored in your
browser, separate from instance configuration and model context.

Each column scrolls within the browser window. Message history, instance controls,
configuration, and Activity have their own scroll areas. The message input stays
at the bottom of the Conversation sidebar.

### Graph display

Graph views start with **Name only**. You can choose **Name and label** or
**Label only** in Display settings. Your text choice and type filters are kept
for each instance while the control panel is open, including when the graph updates.

The graph updates after saves made during runs managed by this server. If a
separate CLI Host changes the graph, use the graph toolbar's **Refresh** button
to load those changes.

### Instances and configuration

The sidebar shows a directory tree on the Host. Click a folder to select it;
use its arrow to expand or collapse it. Folders load when expanded, without
scanning the full directory hierarchy. **Refresh** reloads the selected folder.
Loading and access errors appear beneath the affected folder.

Folder selection is separate from the active instance. **Open instance** opens
the selected folder. **New instance** asks for a name, creates a directory beneath
the selected folder, and opens Configuration. It does not initialize or start it.
You can keep browsing, refreshing, or changing the root during a run, but opening
and creating instances are disabled until the run stops or pauses.

You can navigate the tree with Up/Down, expand with Right, and collapse or move
to a parent with Left. Home/End select the first/last visible folder. Enter or
Space selects a folder; **Open instance** remains an explicit action.

**Choose root** opens the directory picker, where you can browse or enter a path.
To set the starting root when launching the server, use:

```bash
bootstrap-graph --serve --open --browse-root /srv/instances
```

An explicit `--browse-root` takes precedence over the browser’s remembered root.
Otherwise the tree uses the remembered root, falling back to the Host’s launch
directory if that folder is unavailable. Without a remembered root it starts at
the launch directory. Changing the tree root does not change the active instance,
the Host’s working directory, tool workspaces, or filesystem permissions. The
browse root is a starting location, not an access restriction.

Existing paths are never overwritten. **Recent instances** remembers paths in
your browser for this server address. Browser storage may be unavailable or cleared;
you can always use **Choose root** to browse or enter a path again. A different
server port has separate browser preferences. Instance selection is shared by tabs connected to the same
server; one instance can run at a time.

The panel reads inputs from the instance directory and uses `<home>/state` for
its graph. CLI path overrides such as `--state-dir` do not apply to the panel.

For a new directory, **Configuration** displays editable defaults. Review the
model, API-key environment-variable name, call limits, and optional starting
purpose. **Advanced** contains execution, retry, and retention
settings. Blank settings use their documented defaults; field descriptions and
placeholders explain them. Enter the credential’s environment-variable name,
not the credential itself.

Choose **Initialize instance** to prepare a new instance without calling the
model. It saves the reviewed configuration when none exists and creates missing
input files. The **Instance files** list shows what is present and what is missing.
Existing inputs and graph state stay in place.

If `runtime.toml` already exists, choose **Save configuration** to save your edits
before initializing the remaining inputs. The GUI and CLI use the same preparation
logic, but the GUI lets you review defaults first; CLI `init` creates files for
you to review afterward.

You can enter a starting purpose only before a starting graph or active state
exists. After initialization, the disabled field shows the purpose from
`initial-graph.ttl`. It continues to show that starting text even if the model
later changes its purpose in the working graph.

**Form** and **Edit TOML** show the same unsaved configuration. Switching between
them does not write a file. The form changes only values you edit, preserving
comments and unchanged TOML formatting. If TOML is invalid or unsupported, it
stays in the text editor so you can correct it.

**Save configuration** checks and saves the draft without replacing either the
starting graph or the working graph. If another client changed the file since
you loaded it, the save is refused. **Reload** lets you review the newer file
after confirming that your unsaved edits can be discarded. Save or reload before
starting or resuming a run.

The panel briefly locks instance selection while loading, converting, or saving
configuration. If another tab selects a different instance, messages already
being composed are preserved and commands meant for the previous instance are
refused.

While an instance is running, configuration and instance selection are locked.
Start becomes available when the required inputs are present and configuration
is valid. You can run one instance at a time from a panel; the instance lock also
prevents simultaneous execution from another Host.

The bottom of the Instance sidebar keeps the run controls together:

| Control | What it does |
| --- | --- |
| **Start** | Begin a new invocation from the retained graph and current instructions, leaving prior conversation history behind. |
| **Pause** | Wait for the current API request and action to finish, then save an eligible pause. |
| **Resume** | Continue the most recent eligible paused run with its saved conversation and instructions. The [resume checks](#completed-and-paused-cycles) still apply. |

Cycle and call limits apply to every invocation. Disabled buttons have tooltips
explaining their actions. When both Start and Resume are available, a note beneath
them explains the choice. Selecting an older run in Activity does not change which
run Resume will continue.

### Graph, conversation, and activity

The **Graph panel** embeds [Turtle Explorer](https://github.com/adamjpatterson/ttl-explorer)
and refreshes when a new revision is saved. Before the first run, it displays the
starting graph. Viewing the graph does not modify it. The explorer toolbar
contains Refresh and Show/Hide details controls. Search and selected-node facts
appear in its collapsible left details pane. You can inspect relationships and
export the current view as SVG. Click legend types to hide or show their nodes;
**Show all** restores all types. A node with multiple types remains visible while
any type is enabled. Hiding property nodes keeps relationship edges between
visible resources. Search and RDF facts still include hidden nodes, and SVG
exports reflect the filtered view. Type filters survive graph revision refreshes
and are remembered separately for each open instance during the panel session.

The panel receives live updates through a Server-Sent Events connection.
**Connected** and **Reconnecting…** describe the browser connection, separately
from the instance’s execution status. The browser reconnects automatically and
reloads retained state. Closing the tab does not stop the instance; use **Pause**
when you want to pause execution. Commands and saved-event retrieval use HTTP.

The **Conversation sidebar** shows model text and your messages. If the model
calls `request_message`, answer in the message input at the bottom. The
`human_timeout` setting limits how long it waits for you to start typing. Once
you begin, it waits for you to submit. Ctrl+Enter or Command+Enter sends a message
or reply.

You can queue input before or during a run. Before the next API request, the
Host saves it in conversation history. Answers to questions arrive as tool results.

During an API retry, new messages wait so the Host can resend the same request.
**Delivered** means the Host saved your input for a model request. It does not
confirm that the provider received it; an input-size limit or API failure can
still pause the run before sending.

Queued input and the live Conversation display are held in server memory.
Messages still in the inbox can be lost when the server stops. Once the Host
accepts a message, it saves it in the conversation session. Consolidation keeps
active Operator input; a fresh **Start** leaves prior conversation input behind.
Execution records provide a separate history of what happened.

The **Activity** view follows the current run automatically, or shows the most
recent run when the instance is idle. You can select an earlier run from the
**Run** list to load its events immediately. That selection stays in place when
a new run starts; choose **Current run** to follow new activity again. Each saved
run is listed with its local date, time, and status.

You can expand a table row to inspect its fields. The [Activity events](#activity-events)
reference explains each event name and the fields to look for. Selecting a run changes only
what Activity displays; execution controls remain in the Instance footer.
You can drag the right edge of any column header to resize it. With a resize
handle focused, Left/Right adjusts its width and Home selects its minimum width.
Double-click a handle to restore that column's default. Time starts at 120 px,
Cycle at 70 px, and Event at 180 px. Details fills the remaining space and can
be widened to make room for longer content. Browser storage remembers your
choices across updates and reloads. A wider table scrolls inside Activity.
Expanded event details stay open when live rows arrive.

The table shows up to 500 event summaries at a time. Choose **Earlier events** to
read the preceding page, or **Latest events** to follow new activity again. Large
API payloads do not displace neighboring rows merely because they exceed a byte
window. Full fields load from the saved journal when you expand a row. Events
larger than 16 MiB have an explicit notice; use the CLI inspection commands for
their complete payloads. These display limits do not remove execution records.

### Pausing and shutdown

Choose **Pause** to stop after the current API request and action finish. It does
not cancel a request or shell command already in progress. The Host saves returned
results before pausing, so Resume does not repeat completed tools. A waiting
question receives an `unavailable` result. If the model ends the run first, that
completion is kept.

Closing a browser tab does not stop the Host. To shut down the panel, press
Ctrl+C in its terminal. The Host requests a pause, waits for current work to
finish, and exits. Save configuration edits before shutting down. If queued
messages matter to the current work, wait for the Host to accept them as delivered;
messages still in the inbox are not saved.

## Activity events

Each event names something the Host observed or did. You can search this section
using the exact name shown in Activity, such as `api_request` or `api_response`.
Expand a row in the GUI to see its fields.

An API request asks the model what to do next. Its response can add graph
statements and request an action. The Host checks the response, saves accepted
changes, and returns the action's actual result in the next request. This work
stays in one cycle until consolidation starts another. Rejected responses and
API retries still count as calls, even when the task does not advance.

A run can contain several cycles; `cycle_finished` identifies their boundaries.

### Common fields and identifiers

The Host appends saved events to `events.jsonl`. Activity shows newest entries
first, so read from bottom to top to follow the file's sequence. If result
recording was interrupted, recovery can append the saved completion events later;
their `event_id` fields identify them and their saved timestamps are preserved.

| Field | Meaning |
| --- | --- |
| `event` | Event type, using the names below |
| `time` | Unix timestamp in seconds; Activity displays it in your local time |
| `cycle` | Cycle number within this invocation, when applicable |
| `call` | API-attempt number within this invocation; retries also receive a new number |
| `calls` | Total API attempts so far, including failed attempts and retries |
| `revision` | Saved graph revision associated with this event |

An action's `call_id` identifies that execution. It is different from the
API-attempt number in `call`. Match `tool.call_id` in `tool_requested` to
`call_id` in `tool_result`. Events using `source_call_id` refer to that same tool
call. Human messages and requests have separate `message_id` and `request_id`
identifiers.

Live GUI events also carry a `sequence` number assigned by the panel. It orders
its in-memory observations; it is not a saved journal field or a graph revision.

### Run and cycle lifecycle

| Event | What it means | Fields to inspect |
| --- | --- | --- |
| `configuration` | Records the settings and System instructions selected for this invocation | `model`, `base_url`, `local`, `worker_user`, `home`, `state_dir`, `workspace`, `invocation_id`, `resume_source`, `instructions`, `config` |
| `state_ready` | The Host has prepared or validated the working graph for a fresh run. This can reuse existing state; it does not necessarily create a revision. It is omitted when resuming a paused run. | `revision`, `invocation_id` |
| `started` | The execution loop is beginning, including when resuming | `execution_policy` |
| `cycle_started` | A cycle begins | `cycle`, `revision` |
| `cycle_resumed` | An eligible checkpoint is restored | `cycle`, `revision` |
| `cycle_finished` | A cycle consolidated or ended | `cycle`, `revision`, `continue_running`, `cause` |
| `paused` | Execution is pausing | `reason`, `cycle`, `calls` |
| `stopped` | The model selected stop or wait | `reason`, `cycle`, `calls` |
| `interrupted` | The Host caught a keyboard interruption during execution | No additional fields beyond `event` and `time` |
| `record_retention_warning` | Final record bookkeeping or cleanup failed; the run outcome is unchanged | `warning` |

`continue_running: true` in `cycle_finished` requests another fresh cycle; the
Operator's limits still apply. The Host records `paused` with `reason: "cycle_limit"`
when that ceiling prevents continuation.

API-attempt numbering restarts for each invocation. Resume continues the
saved cycle number with a fresh allowance of calls and cycles.

See [Completed and paused cycles](#completed-and-paused-cycles) for stopping
reasons and which pauses can be resumed. `interrupted` is not a supported pause;
inspect its records before deciding how to continue.

### API requests and retries

| Event | What it means | Fields to inspect |
| --- | --- | --- |
| `api_request` | Records the request body immediately before the Host calls the API, after limit checks and any required delay | `cycle`, `call`, `input_bytes`, `request` |
| `api_response` | The provider returned a response. The Host records it before checking status and interpreting the submission. | `cycle`, `call`, `response.status`, `response.output`, `response.usage` |
| `api_error` | The API attempt raised an exception | `cycle`, `call`, `error_type`, `status_code`, `retryable`, and available `request_id`, `error_code`, `error_param`, `error_message` |
| `api_retry_scheduled` | The Host scheduled a retry after an eligible API error | `cycle`, `call`, `retry`, `delay_seconds` |

Expand an `api_error` row to see the provider's request ID, error code, parameter,
and message when available. These details can help identify a rejected input or
correlate an error with provider support. Messages are limited to 2,048 characters;
the other diagnostic fields are limited to 256 characters. The Host redacts known
credentials and common credential formats and omits raw SDK exception text and
HTTP headers. Provider messages can still quote request content, so keep execution
records private. Missing fields mean the provider supplied no usable value.

Expand an `api_request` row to see `request`, the body passed to the Responses
API. The collapsed row identifies its model, call number, and input size.

| Request field | What you can learn from it |
| --- | --- |
| `model` | Which model receives this request |
| `instructions` | Historical requests may use this field; current requests place fixed instructions in the leading developer message |
| `input` | Fixed developer instructions and the saved context in the selected message layout; the Host also retains calls, results and provider continuation items |
| `tools` | Custom tools and lifecycle function tools |
| `max_output_tokens` | The configured output-token allowance for the response |
| `reasoning` | Reasoning settings when configured; otherwise omitted |
| `parallel_tool_calls` | Always `false` |
| `store` | Whether provider-side response storage is requested; the Host sets this to `false` |
| `include` | Additional response fields requested by the Host, including encrypted reasoning content for continuation |

This records the SDK request body, not HTTP headers or credentials. The configured
API endpoint is recorded in the invocation's `configuration` event. Each attempt,
including a retry, has its own request event; repeated context increases record
size. [Execution-record retention](#execution-record-retention) controls how many
invocation directories you keep.

The response object can also contain `instructions` and other request settings.
Those fields describe the request; the model's generated items are under
`response.output`.

`api_response` does not mean the task or cycle is finished. Even
`response.status: "completed"` describes that API response; its output may ask
the Host to run tools. A response with another status is not executed. The Host records `protocol_error`
and pauses with `reason: "invalid_response"`.

`input_bytes` measures the Host's serialized instructions, conversation, and tool
definitions for its input-size check. It is not a token count. `response.usage`
contains provider-reported usage; the token total shown in Activity is not simply
the length of the model's visible answer.

`retryable: true` classifies an error; it does not guarantee a retry. Retry settings
and call limits determine whether another attempt is possible.
`api_retry_scheduled.call` identifies the failed attempt; the next
`api_request` has a new `call` number. The retry repeats the request without
rerunning completed tools. See [API retries](#api-retries) for the delay policy.

### Actions and graph saves

`tool_requested` and `tool_result` describe Host execution.

Completion events include an `event_id`. If the Host saved a result but was
interrupted before recording it in the journal, recovery uses that ID to append
any missing event once. It does not run the action again.

| Event | What it means | Fields to inspect |
| --- | --- | --- |
| `proposal_rejected` | Validation rejected the proposal before dispatch | `cycle`, `error`, `action_started`, `execution`, `call_ids` |
| `tool_requested` | The Host is about to process one action | `cycle`, `tool.name`, `tool.call_id`, `tool.arguments` |
| `tool_result` | The Host recorded a call outcome | `cycle`, `call_id`, `result` |
| `exchange_commit` | The exchange changed the graph | `cycle`, `revision` |
| `protocol_error` | The Host could not interpret a provider response and paused with `invalid_response` | `error` |
| `execution_error` | Execution could not continue safely | `error_type` |

`tool.arguments` is a JSON string. In a result, `tool_result.result.ok` tells you
whether the Host's action handler returned a result. It does not tell you whether
a shell command succeeded: inspect `result.result.returncode` and `timed_out`.
For example, `ok: true` with `returncode: 1` is a command failure.

An execution exception records `error_type`. An exception alone does not prove
that the action had no effect before failing.


### Human communication

| Event | What it means | Fields to inspect |
| --- | --- | --- |
| `human_request` | The model's `request_message` call has been recorded before waiting for your answer | `cycle`, `source_call_id`, `request_id`, `message` |
| `human_reply_received` | An answer to that request has been accepted | `cycle`, `request_id`, `message_id`, `answer` |
| `human_message_delivered` | Queued input has been saved for the next API request (execution session) | `cycle`, `message_id`, `text` |
| `message_sent` | The Host durably accepted a model message from `send_message` | `cycle`, `source_call_id`, `message_id`, `message`, `reply_to` |
| `message_output_unavailable` | The message was accepted, but writing it to the output destination failed | `message_id` |

`message_sent` records Host acceptance. Sends are independent messages with `reply_to` set to `null`.

A queued message can appear in Conversation before `human_message_delivered`.
That event means it has been prepared for the next request; it is not a provider
acknowledgement. An input-size check can still pause execution before sending it.

A requested answer appears in the tool result. A timeout or unavailable input produces
no `human_reply_received`; inspect the request's `tool_result` for its status.

### GUI notices and console summaries

| Event | Where it appears | What it means |
| --- | --- | --- |
| `host_notice` | Live GUI Activity | A Host diagnostic or notice, with its text in `text` |
| `server_started` | Server startup with `--serve --json` | Connection descriptor with `url`, `api_url`, `token`, `bind`, and `port`; see the [Host API](api.md) |
| `result` | JSON console output with `--verbose --json` | Final invocation summary, with `status`, `reason`, `calls`, `cycles`, `home`, and `records`; interruption summaries omit `cycles` |

These event types are not written to `events.jsonl`. A `host_notice` can
include startup information, an error, or a final status. It is not a model
message or a tool result. The console-only `result` summarizes the invocation;
ordinary `run --json` output provides the summary without an event label.

### Example: an action followed by assessment and stopping

This example runs a shell command, saves an assessment and stops.

```text
configuration
state_ready
started
cycle_started
api_request             call 1
api_response            requests a shell command
  tool_requested        shell
  tool_result           actual command outcome
api_request             call 2, with the result
api_response            adds assessment triples and calls stop
  tool_requested        stop
  tool_result           lifecycle outcome
cycle_finished          continue_running: false
exchange_commit         assessment saved in a new graph revision
stopped                 reason: model_requested_stop
```

Rejections, retries, human input, and consolidation can add events to this sequence.

## Commands

```text
bootstrap-graph COMMAND [OPTIONS]
python -m bootstrap_graph COMMAND [OPTIONS]
```

Both entry points accept the same commands. You can use the `--local` argument
for controlled tests under your own account. For
[separate-user deployment](deployment.md), you need to configure `worker_user`
and start the Host as root. Commands other than `run` make no
model requests and do not require an API key or configured model.

| Command | Purpose |
| --- | --- |
| `init` | Prepare Operator input files for you to review before running the instance |
| `run` | Start from the saved graph, create it from the starting graph on the first run, or resume a supported pause |
| `runs` | List saved invocation records as JSON without starting a worker or model |
| `summary` | Summarize one invocation’s outcomes, API attempts, tools, and cycles as JSON |
| `events` | Read and filter saved journal events as JSON Lines |
| `inspect` | Print the current saved Process graph and revision metadata as JSON |
| `adopt-system` | Install reviewed Bootstrap instructions for a compatible initialized instance |

### `init`

```bash
bootstrap-graph init --local --home .bootstrap
```

`init` prepares `system.md`, `initial-graph.ttl`, and `runtime.toml` for review.
It first creates the Operator-owned `instance.json`, which records the supported
formats and the creating package version. It then creates missing inputs without
replacing existing ones. If you supply `--config`, it uses that configuration
file directly rather than copying it into the instance directory.

You do not need an API key for this step. The command does not call the model or
create the working Process graph. The first run creates that graph and begins
calling the model. The [instance files](#instance-files) section explains each
file's role.

Before the first `run`, you should review the inputs. You can select the model
and limits in `runtime.toml` and set the initial purpose with `init --purpose`.
The default purpose asks the model to choose a question, investigate it, retain
what it learns, and develop its process from actual results. To choose other
starting inputs, use `--graph` for a graph the worker can read, or `--system` for
Bootstrap instructions. Existing starting copies stay in place.

An existing prepared or active instance must already have a supported manifest.
`init` does not adopt an unversioned instance or convert its inputs and state.
See [Instance compatibility](#instance-compatibility).

You can choose a different home directory to create an independent instance:

```bash
bootstrap-graph init --local --home .instances/inquiry-01
```

For separate-user setup, you can choose the account when preparing a new configuration:

```bash
bootstrap-graph init --home /srv/bootstrap-graph/example --worker-user bootstrap-worker
```

Run this as the protected Host account (root) after creating the worker account.
Initialization creates missing state/work directories that are direct children of
its root-owned, non-writable instance home, then assigns those new directories to
the worker. It does not change ownership of existing directories or provision
custom external paths. If an existing configuration selects a different account,
edit that configuration explicitly rather than overriding it with this argument.

### `run`

Set the environment variable named by `api_key_env`—normally `OPENAI_API_KEY`—
in the shell where you will start the Host. Then run:

```bash
bootstrap-graph run --local --home .bootstrap --verbose
```

After `init` and your review, `run` loads the System instructions and configuration
and begins making model requests. The first run creates the working Process graph
from `initial-graph.ttl`. Later fresh runs load the retained graph and leave prior
conversation history behind. Editing the starting file does not replace the
working graph.

Changed System instructions take effect on a fresh run. Resume instead restores
the paused run's original instructions and conversation.

If required configuration or instruction files are missing, the command reports
an error rather than recreating them. You can use `init` to prepare missing inputs.

`--workspace` selects the shell working directory. `--state-dir` and `--log-dir`
select storage locations. To continue an unfinished cycle instead of starting
fresh, you can provide the paused run’s records directory with `--resume`:

```bash
bootstrap-graph run --local --home .bootstrap \
  --resume ".bootstrap/records/<invocation>"
```

You need to replace the example records path with the path printed by the paused
run. Resume restores the original instructions and completed tool results.
The [completed and paused cycles](#completed-and-paused-cycles) section explains
which pauses you can resume. You cannot combine `--system` with `--resume`.

### `inspect`

```bash
bootstrap-graph inspect --local --home .bootstrap
```

You can use `inspect` to read the saved graph, its revision details, and its file
locations as JSON. The working graph must already exist; `init` alone prepares
only the input files. This command does not call the model or print execution logs.
You can select a different state directory with `--state-dir`. If you supply
`--workspace`, the returned workspace location reflects that choice.

### Inspect invocation records

You can inspect saved activity without an API key, a worker account, or a running
server. These commands read records without changing the instance.

```bash
bootstrap-graph runs --home .bootstrap --json
bootstrap-graph summary --home .bootstrap --record INVOCATION_NAME --json
bootstrap-graph events --home .bootstrap --cycle 2 --tool shell --json
bootstrap-graph events --home .bootstrap --event api_request --limit 1 --json
```

`runs` returns an array, ordered by directory name from newest to oldest. Each
entry contains `name`, `path`, `created_at`, stored `status`, `execution_policy`, and `resumable`.
The resume flag identifies a candidate; the Host still checks eligibility before
resuming. Stored status does not prove that a process is currently active.

`summary` and `events` use the most recent invocation unless you choose one with
`--record NAME_OR_PATH`. The name or path must belong to the instance’s records.
A summary includes `record`, `event_counts`, `tool_counts`, `api_attempts`,
`cycles`, `revisions`, `failed_tools`, `failures`, and `last_outcome`. These are recomputed
from saved events; they do not assess factual accuracy or graph reasoning.

`failures.counts` separates `rejected_responses`, `command_failures`, and
`api_failures`. Rejected responses did not execute their proposed actions.
Command failures include nonzero exits, timeouts and reported execution errors;
a claimed action with an unknown outcome still requires inspection. API failures
include failed attempts that later succeeded on retry and incomplete responses.
Counts cover the complete saved run and exclude an unfinished final journal line.
Some journals may not contain assertion-only rejection events; the Host
does not infer missing failures. The older `failed_tools` field retains its narrower
count of error receipts; use `failures` for the categorized counts.

You can click these counts in Activity to filter the table. **All events** clears
the filter. Earlier-page navigation searches matching events throughout the run,
and the counts stay tied to the complete selected run.

```bash
bootstrap-graph summary --home .bootstrap --json | jq '.failures'
bootstrap-graph events --home .bootstrap --failure command_failures --json
bootstrap-graph events --home .bootstrap --failure api_failures --limit 10 --json
```

`events` prints complete journal objects, one per line, in their original order.
You can select a cycle with `--cycle`, repeat `--event` to include several event
types, or repeat `--tool` to include several tools. Different filter groups are
combined: `--cycle 2 --tool shell` selects shell events from cycle two.
Tool filters match tool calls or graph actions to results and related events, including
answers linked to a human request and failed delivery notices. They do not
attribute neighboring API requests to a tool. Repeated filters accumulate even
when you place some options before the command name and others after it.

`--limit N` selects the newest N records for `runs`, or the last N matching events
for `events`; zero, the default, leaves the result unlimited. Event output stays
in chronological journal order. An incomplete final line is skipped while a run
is writing; a malformed complete line produces an error.

All three commands use `log_dir` from the selected configuration. A relative
`log_dir` is resolved beside that configuration file. Without `log_dir`, records
come from `<home>/records`, even when you select another configuration with
`--config`. You can also specify `--log-dir` directly to inspect records when the
configuration needs repair. An unreadable records directory, or a path that is
not a directory, produces an error rather than an empty result. A shared log
directory includes only records whose ownership metadata matches the selected
instance. The instance’s own `records` directory also accepts legacy
records and records saved before a relocation.

Successful inspection output is always JSON or JSON Lines. Adding `--json` also
makes argument and operational errors machine-readable. You can use command-specific
help, for example `bootstrap-graph events --help`, to see its options.

You can pipe these results into `jq`. In Bash, `pipefail` ensures a failed CLI
command is not hidden by a successful filter:

```bash
set -o pipefail
bootstrap-graph runs --home .bootstrap --json | jq '.[] | {name, status, resumable}'
bootstrap-graph summary --home .bootstrap --json | jq '{api_attempts, failed_tools, last_outcome}'
bootstrap-graph events --home .bootstrap --event tool_result --json | jq 'select(.result.ok == false)'
```

For live control and message exchange, an agent can use the [Host API](api.md).
Direct CLI runs remain non-interactive; inspection commands do not attach to or
control an independently running Host.

### `adopt-system`

```bash
bootstrap-graph adopt-system --local --home .instances/inquiry-01 \
  --system /path/to/system.md
```

Use this command after reviewing replacement instructions for an idle instance
that already has a working graph. It installs the new instruction file in one
step, leaving the Process graph, revisions, manifest, and records unchanged.
It makes no model requests. Without `--system`,
it installs the local or bundled Markdown template.
A fresh **Start** uses the new instructions. **Resume** keeps the original ones.
The JSON result gives the instance `home`, active `revision`, and installed path
under `system`.
See [instruction selection](#instruction-selection).

## Command-line arguments

The table below shows which commands use each argument. The command-line parser
accepts some arguments even when the selected command does not use them; those
arguments have no effect. The combinations listed after the table are rejected.

| Argument | Default | Effect and relevant commands |
| --- | --- | --- |
| `-h`, `--help` | Not set | Show command usage and available options, then exit |
| `--serve` | Off | Start the control panel server instead of a CLI command |
| `--port NUMBER` | `0` (available port) | Select the control panel port; requires `--serve` |
| `--open` | Off | Open the panel in a browser; requires `--serve` |
| `--browse-root PATH` | Remembered root, then Host launch directory | Set the initial sidebar tree root to an existing directory; requires `--serve` |
| `--bind ADDRESS` | `127.0.0.1` | Listening IPv4 or IPv6 address; requires `--serve` |
| `--home PATH` | CLI: `.bootstrap`; GUI: none | Instance home; optionally selects a directory with `--serve` |
| `--config PATH` | `<home>/runtime.toml` | Select an Operator configuration file directly; all commands; explicit files must exist and are not copied |
| `--worker-user` | None | Preselect an existing worker account for new configuration with `init` or `--serve`; existing configuration is preserved |
| `--local` | Not set | Run worker operations as the current user; refuses root and cannot be combined with configured `worker_user` |
| `--purpose TEXT` | Starting graph’s purpose | Set the initial `q:Purpose` description with `init` only; requires no existing seed or active state |
| `--graph PATH` | See [starting graph selection](#starting-graph-selection) | External initial Process graph for `init` only, used when the starting copy is missing; read as the worker |
| `--system PATH` | See [instruction selection](#instruction-selection) | Explicit Bootstrap instructions for `init`, `run`, or `adopt-system` |
| `--workspace PATH` | Configured `workspace`, otherwise `<home>/work` | Shell working directory for `run`; workspace location metadata for `inspect` |
| `--state-dir PATH` | `<home>/state` | State location for `init`, `run`, `inspect`, and `adopt-system`; there is no equivalent TOML setting |
| `--log-dir PATH` | Configured `log_dir`, otherwise `<home>/records` | Records parent directory for `run`, `runs`, `summary`, and `events` |
| `--resume PATH` | Not set | Records directory for a supported pause; only `run` |
| `--record` | Most recent | Invocation name or path for `summary` and `events` |
| `--cycle` | All | Positive cycle number for `events` |
| `--failure` | All | Failure category for `events`: `rejected_responses`, `command_failures`, or `api_failures` |
| `--event` | All | Event type for `events`; repeat to include several |
| `--tool` | All | Tool or graph action name for `events`; repeat to include several |
| `--limit` | `0` | Maximum records for `runs` or last matching events for `events`; `0` is unlimited |
| `--verbose` | Off | Live progress for `run`; readable text on stderr, or full JSON events on stdout with `--json` |
| `--json` | Off | Machine-readable errors; for `run`, final JSON or live events with `--verbose`; for `--serve`, one JSON connection descriptor |

`--serve` accepts `--home`, `--local`, `--bind`, `--port`, `--browse-root`,
`--open`, `--worker-user`, and `--json`; it cannot be
combined with a command or other command-specific options.

`--system` is supported by `init`, `run`, and `adopt-system`, and
cannot accompany `--resume`. Without `--local`, a configured non-root
`worker_user` and a root Host are required.

### Paths and precedence

Relative paths on the command line start from the directory where you run the
command. Relative `workspace` and `log_dir` paths in `runtime.toml` start from
that configuration file's directory. For example, `workspace = "work"` in
`/tmp/settings.toml` selects `/tmp/work`, even if your instance lives elsewhere.

You can override the configured workspace or records location with `--workspace`
or `--log-dir`. If you choose a different state location with `--state-dir`, you
need to supply that argument again on later commands that use the same state.

For example:

```bash
bootstrap-graph init --local --home .instances/another \
  --system system.md --graph graph.ttl
bootstrap-graph run --local --home .instances/another --workspace /path/to/project
```

### Starting graph selection

If `<home>/initial-graph.ttl` already exists, `init` leaves it in place. Otherwise,
it chooses a starting graph in this order:

1. The file you supply with `--graph`.
2. A `process.ttl` file in your current working directory.
3. The default bundled with the package.

The worker reads and validates an external graph before the
Host saves the starting copy. A base declaration keeps relative RDF
links pointing to the same locations as in the original file.

The `run` command uses the existing working graph whenever one is available. On
the first run, it needs the reviewed `<home>/initial-graph.ttl` instead; the worker
validates that file before creating state. You choose external starting graphs
during `init`, not with `run`. Once working state exists, a missing starting file
does not prevent execution, and `run` does not recreate it.

### Initial purpose

Without `--purpose`, the starting graph’s purpose is retained. The bundled
**[Process graph](../src/bootstrap_graph/templates/process.ttl)** defines it as:

> Choose a concrete question, investigate it, retain what you learn and develop your process from actual results.

You can set an initial purpose when you prepare the inputs:

```bash
bootstrap-graph init --local --home .instances/example \
  --purpose "Investigate how graph revisions support continued inquiry."
```

After reviewing those inputs, you can start the instance with `run`:

```bash
bootstrap-graph run --local --home .instances/example
```

The `--purpose` argument sets the `rdfs:comment` on `urn:bootstrap:Purpose` in the
starting graph and leaves its other properties unchanged. Your text is stored as
an RDF literal. If you supply a custom graph, it needs to contain that subject.
The model can revise the purpose later.

You can use this argument only during `init`, before `initial-graph.ttl` or working
state exists, including state selected with `--state-dir`. Empty text is rejected.
If you want to change the initial purpose after preparing the files, you can edit
`initial-graph.ttl` before the first run.

### Instruction selection

The bundled instructions are in [system.md](../src/bootstrap_graph/templates/system.md).
It is a nonempty Markdown file containing the Operator’s Bootstrap instructions.
The Host appends the exchange contract.

- `init` preserves existing inputs. When instructions are missing it copies
  `--system PATH`, otherwise a local template from the working directory, otherwise
  the bundled Markdown. Review local templates before initializing.
- `run` requires a prepared file. An explicit `--system PATH` overrides it for
  that invocation without changing the instance. Omit this option for `--resume`.
- [`adopt-system`](#adopt-system) installs replacement Markdown instructions for
  subsequent runs.

Instructions must be a nonempty `.md` file. Unsupported prepared inputs require
Operator review; the Host does not convert them automatically.

## Configuration

Review `<home>/runtime.toml` before running an instance. It selects the model,
worker account, request limits, and other Host behavior. `init` creates a missing
configuration from a local `runtime.example.toml` or the packaged default.
An explicit `--config` selects an existing file directly. `run` and Resume require
prepared configuration; they do not create it.

The execution protocol is recorded in `instance.json`, not selected in
`runtime.toml`. There is no `execution_protocol` configuration setting, and
unknown fields are rejected.

The bundled [runtime.example.toml](../src/bootstrap_graph/templates/runtime.example.toml)
provides starting settings, including a model and reasoning effort.

**Example settings and built-in defaults are different.** The bundled example
allows 32 cycles, 320 calls per invocation, ten calls per cycle, an 8,192-token
output limit, and no additional call interval. The tables below give the defaults
used when you leave a setting out of your configuration.

### Host settings

These settings belong at the top level of `runtime.toml`, before `[limits]`.

| Setting | Type | Built-in default | Purpose and accepted values |
| --- | --- | --- | --- |
| `message_layout` | string | `"assistant_user"` | Experimental API role presentation: `document`, `segmented_user`, `assistant_user` or `user_assistant`; must match when resuming |
| `authorship_labels` | string | `"none"` | `none` or `explicit`; explicit labels require a segmented layout and must match when resuming |
| `consolidation_roles` | string | `"preserve"` | `preserve` keeps retained content's origin-based role assignment after consolidation; `reset` presents the consolidated graph as a new user-role seed; no presentation difference in `document` |
| `external_input_role` | string | `"mapped"` | `mapped` follows the selected layout, including assistant-role external input in `user_assistant`; `user` always presents external input as user-role |
| `role_mapping_explanation` | string | `"none"` | `none` omits an explanation of the selected mapping; `explicit` adds one to the fixed instructions on a fresh Start |
| `model` | string | Required for `run` | Model identifier understood by the selected service; must match the original model when resuming |
| `base_url` | string | `OPENAI_BASE_URL`, otherwise `https://api.openai.com/v1` | HTTP(S) API base URL; its Responses endpoint and request options must be compatible; must match when resuming |
| `api_key_env` | string | `"OPENAI_API_KEY"` | Name of the environment variable containing the credential; put the key in the environment, not this file |
| `reasoning_effort` | string | Omitted from the API request | Reasoning effort sent to the service; supported values depend on the selected model |
| `temperature` | number | Omitted from the API request | Optional sampling temperature, from `0` to `2`; the selected model may support a narrower range or require the default |
| `top_p` | number | Omitted from the API request | Optional nucleus-sampling probability mass, from `0` to `1`; supported values depend on the service, model and reasoning setting |
| `worker_user` | string | Unset | Existing non-root Linux account for separate-user execution; required without `--local` and must be unset with `--local` |
| `workspace` | string | `<home>/work/` | Shell starting directory; relative configured paths resolve from the configuration file’s directory |
| `log_dir` | string | `<home>/records/` | Parent directory for invocation records; relative configured paths resolve from the configuration file’s directory |
| `api_retries` | integer | `2` | Additional attempts after a temporary API failure; `0` disables retries; must be a nonnegative integer |
| `retry_initial_delay` | number | `1.0` | Positive, finite initial backoff ceiling in seconds |
| `retry_max_delay` | number | `30.0` | Positive, finite maximum backoff ceiling, at least `retry_initial_delay`; a server-requested wait may be longer |
| `tool_timeout` | number | `60` | Positive, finite seconds allowed for a shell command before timeout handling |
| `output_limit` | integer | `32000` | Positive byte limit read from each captured shell output stream for its returned result |
| `max_revisions` | integer | `0` | Number of saved graph snapshots to retain, including the active revision; `0` keeps all; must be a nonnegative integer, not a boolean |
| `max_records` | integer | `0` | Number of closed invocation-record directories to retain per instance in the configured log directory; `0` keeps all; must be a nonnegative integer, not a boolean |

`tool_timeout` governs shell commands. On completion or timeout, the worker kills
remaining processes in the command's process group; deliberately detached
processes are not contained. `output_limit` applies separately to stdout and
stderr and limits returned bytes, not writes to temporary capture files.

### Message layout

Most users can leave these settings at their defaults. They change how the Host
presents ordinary text to the model API, not which graph statements are valid or
which tools may execute.

The default, `assistant_user`, resembles ordinary conversation: the starting graph
is a user message, model text is assistant text, and ordinary Host additions are
user text. Tool calls and results always keep the API's required types
and IDs. They are not ordinary text messages in this table.

Choose a layout in **Configuration → Advanced**, or set `message_layout`:

| Value | Model submissions | Host additions |
| --- | --- | --- |
| `document` | Retained graph as one user message | Tool results remain separate |
| `segmented_user` | Separate user messages | Separate user messages |
| `assistant_user` | Assistant messages | User messages |
| `user_assistant` | User messages | Assistant messages |

Fixed instructions stay in the first developer message. The starting graph is
presented as user text. Ordinary work adds messages at the end without changing
earlier messages.

**Authorship and API role are different things.** A message supplied by the model
can, in an experimental layout, be presented with the user role. The Host still
records its actual author separately. Changing a role cannot make an old command
execute again.

`external_input_role = "mapped"` applies the selected mapping to incoming human
or agent messages too. In `user_assistant`, external input therefore appears as
assistant text and model text appears as user text. Choose `"user"` to keep
external input user-role in every layout. Message IDs and framing still identify
its actual source.

#### Consolidation and retained roles

An assertion is one subject–predicate–object triple. With the default
`consolidation_roles = "preserve"`, surviving assertions keep their recorded
authors after consolidation and assigns their roles using the selected layout.
The model can add and remove assertions without rewriting the whole graph.

For example, a finding added near the end stays there; consolidation does not
move it beside older statements about the same resource. If the same assertion
appears in several messages, the copies keep their original authorship and
positions. RDF treats them as one assertion. Explicitly pruning that assertion
removes every copy.

Consolidation removes temporary comments without regrouping the source. Unchanged
statements keep their text and order. If a prune removes part of an abbreviated
statement, only that statement is rewritten as separate triples. The Host keeps
prefix and base declarations, shared unnamed resources (blank nodes), and the
boundaries of surviving messages. Empty messages disappear. Consecutive messages
can have the same role; the Host does not merge them just to alternate roles.

Choose `consolidation_roles = "reset"` to present the consolidated graph as a new
user-role seed. The same assertions survive, and the Host still records their
origins privately. In `document` layout, both options present one user message.

#### Labels and mapping explanation

Two separate options help make the presentation explicit:

| Setting | What `"explicit"` adds |
| --- | --- |
| `authorship_labels` | Short authorship comments on messages sent to the model. Requires a segmented layout. The comments are not saved as graph edits. |
| `role_mapping_explanation` | An explanation of the selected mapping in the fixed instructions on a fresh Start. The Host renders it as Turtle comments. |

Both default to `"none"`. You can label authors without explaining API roles, or
explain roles without labeling every message. Tool calls, results, and incoming
messages still carry their normal identifying fields when these options are off.
The options change presentation; no layout is established as improving reasoning.

#### Starting and resuming

Changes apply on a new **Start**. **Resume** requires the same values for all five
presentation settings and restores the saved instructions. It also checks the
saved source, history format, and origin records. An unsupported pause needs its
compatible application release.

Review existing System instructions before trying a different layout; older
wording may assume one user message. Use [adopt-system](#adopt-system)
to replace them deliberately. Your provider must accept the selected roles,
including consecutive messages with the same role. Unsupported requests produce
errors; the Host does not quietly select another layout.

### Prompt cache layout

Prompt caching lets a provider reuse processing for an unchanged beginning of a
request. The Host leaves caching to the provider: fixed instructions go in a
leading developer message, and each conversation message uses one text block.
It does not insert explicit cache markers or provider-specific cache options.

Ordinary work appends messages without changing earlier ones, leaving that stable
beginning available for reuse. Consolidation changes the context from the first
removed comment or edited assertion onward. Preserving source order avoids
additional changes caused by regrouping, but does not guarantee a cache hit.

To see what happened, inspect `api_request` for the messages sent and `api_response`
for provider-reported input tokens, cache reads, and cache writes. Compare cost
and latency as well as cache-hit percentage. Cached tokens still occupy context
and may be billed. Availability, retention, eligibility, and pricing depend on
the model and provider.

See the [OpenAI](https://developers.openai.com/api/docs/guides/prompt-caching) and
[OpenRouter](https://openrouter.ai/docs/guides/best-practices/prompt-caching)
guides for provider details. A failed request is not retried under a different
layout.

### Sampling controls

You can set **Temperature** and **Top-p** under **Configuration → Advanced**, or add
`temperature` and `top_p` before `[limits]` in `runtime.toml`. The CLI and Host API
use the same settings as the GUI. For example, to request a lower temperature:

```toml
temperature = 0.2
```

Lower temperatures usually reduce output variation. Top-p is a different sampling
control that limits the probability mass considered when choosing tokens. For a
controlled comparison, change one of these settings at a time. Lower values do
not guarantee correct code, valid Turtle, or fully repeatable responses.

Both settings are optional. A blank form field removes its setting; the Host then
omits that parameter from the API request and uses the provider's default. An
explicit `0` is retained and sent. Values must be finite numbers, not booleans.
Some reasoning models require default sampling settings or reject particular
values. The Host passes your selected values unchanged and reports an API error
if the service rejects them; it does not silently drop them or change reasoning
effort to make the request succeed.

Save configuration changes while the instance is idle. The selected values apply
to subsequent API requests. Sampling or reasoning changes require a fresh
Start; Resume requires its saved values. Resume retains its saved System
instructions; it does not rewrite earlier requests. You can inspect the exact
requested values in each `api_request.request` and the service's reported values
in `api_response.response`. A reported value is not independent confirmation of
the provider's internal decoding behavior.

### API endpoint

You can choose a different Responses API service by setting `base_url` in
`runtime.toml`, before `[limits]`. This setting takes precedence over
`OPENAI_BASE_URL` in the Host environment. Without either setting, the application
uses `https://api.openai.com/v1`.

The URL needs an `http` or `https` scheme and a hostname. It cannot contain a
username, password, query string, or fragment. You supply credentials through the
environment variable named by `api_key_env`, not in the URL. The application
normalizes hostname case, standard ports, and trailing slashes when recording
and comparing endpoints. It keeps path capitalization unchanged.

For example, an OpenRouter configuration can begin with:

```toml
base_url = "https://openrouter.ai/api/v1"
api_key_env = "OPENROUTER_API_KEY"
model = "openai/gpt-4o-mini"
```

You need to set `OPENROUTER_API_KEY` in the environment where you start the Host
and choose a model available to your account. If you started with the bundled
configuration, remove `reasoning_effort` unless the selected model supports it.
Your other settings, including call limits, can remain in the same file.

The service needs a compatible **Responses API** that accepts System instructions,
text output, and the configured request options. The application calls
`<base_url>/responses` and sends `store: false`; Chat Completions compatibility
alone is not sufficient. Bootstrap Graph also requires free-form custom tools
and function tools; this endpoint example does not establish that support for a
particular provider/model. Reasoning settings and message-role support can vary
by model.

OpenRouter [documents a stateless Responses API](https://openrouter.ai/docs/api_reference/responses/overview).

Each run records the resolved `base_url` in its configuration event. A paused
conversation can be resumed only with the same endpoint and model. You can
rotate the API key without changing the endpoint. A pause without a recorded
endpoint needs a fresh run instead, because its original destination is unknown.

### Revision retention

A graph revision is a saved snapshot. By default, the worker keeps every revision.
To keep fewer, set `max_revisions` before `[limits]`:

```toml
max_revisions = 0  # Unlimited; use a positive count to prune.
```

For example, `20` keeps the current revision and up to 19 earlier revisions in its
history. After a successful save, the worker follows the revisions' parent links
to choose what to retain. It uses those links rather than file timestamps and
holds the state lock so another state operation cannot overlap cleanup.

A changed limit takes effect on the next save. Increasing it later cannot restore
snapshots already deleted. Links to a deleted revision's `graph_path` stop working;
a surviving revision's `parent` may still name a deleted revision.

This setting removes old snapshots, not information from the current graph. It
does not touch workspace files or execution records. The model can preserve
important history in its graph or files independently of these snapshots.

If cleanup fails, the new save still succeeds. The worker can return a
`retention_warning`. Initialization prints returned warnings to
stderr. Cleanup is tried again after the next successful save.

The limit counts revisions, not bytes. A partial cleanup can leave more snapshots
than requested, so it is not a hard disk-space quota.

### Execution-record retention

Each invocation has a records directory containing its activity and any pause
checkpoint. By default, all records are kept. To limit them, set `max_records`
before `[limits]`:

```toml
max_records = 0  # Unlimited; use a positive count to prune.
```

Cleanup runs after an invocation stops or pauses. It keeps the current invocation,
its direct resume source, and the most recent eligible records for that instance.
The Host uses creation times from its own metadata, not filesystem modification
times, to order them.

Some records are protected even when keeping them exceeds the limit:

- The current invocation and its direct resume source.
- Active invocations and their resume sources.
- Records belonging to another instance.
- Directories without valid Host-owned `record.json` metadata.

Review interrupted or unidentified records yourself. **Deleting a paused run's
records removes what Resume needs.** Record cleanup does not remove graph
revisions or workspace files.

Cleanup failures produce warnings and, when possible, an event in the current
invocation. They do not change the run's stopped or paused outcome. Like
`max_revisions`, this is a count limit, not a disk-space quota. Neither setting
replaces values already saved in an instance's configuration.

### `[limits]`

These settings go under `[limits]` in `runtime.toml`. They control how much work
one invocation can do, how large its requests can be, and how long human input
waits before typing begins.

| Setting | Type | Built-in default | Purpose and accepted values |
| --- | --- | --- | --- |
| `max_cycles` | integer | `1` | Positive maximum number of cycles started per invocation, including a resumed cycle; the model may stop sooner |
| `max_calls` | integer | `20` | Positive maximum number of model requests across the invocation |
| `max_calls_per_cycle` | integer | `12` | Positive maximum number of model requests within one cycle before pausing |
| `min_call_interval` | number | `0.0` | Nonnegative, finite seconds between the starts of model requests within an invocation |
| `max_output_tokens` | integer | `4096` | Positive output-token limit supplied to the API for each model request |
| `max_input_bytes` | integer | `1000000` | Positive limit on the Host’s UTF-8 JSON size calculation for instructions, conversation, and tool definitions before a model request |
| `consolidation_input_ratio` | number | `0.8` | Require model-authored consolidation at this fraction of `max_input_bytes`; strictly between 0 and 1 |
| `human_timeout` | number | `0.0` | GUI/API requests: seconds to wait for typing to begin; `0` waits without a timer; typing suspends the timer. Direct CLI requests return `unavailable` immediately |

A **call** is one API attempt. A cycle can contain many calls; consolidation starts
the next cycle. Corrections and retries also consume calls. `max_cycles` is only
a ceiling—the model may stop sooner.

Before each request, the Host measures the UTF-8 JSON for instructions,
conversation, and tool definitions. This is a byte budget, not a token count.

With the built-in settings, the Host requires consolidation when input reaches
80% of the 1,000,000-byte budget. It asks the model to retain what matters before
ordinary work continues. The remaining space allows the consolidation exchange
to take place. If retained state still meets the threshold afterward, the run
pauses with `consolidation_size_limit`; review the graph or budget before resuming.

If input already exceeds `max_input_bytes`, the Host pauses without making the
request. A single large addition can cross that limit before another consolidation
request fits. Correction attempts still count toward call limits.

The Host uses `consolidation-request.md` for its budget notice.
You can override it with a file of the same name in the Host’s launch
directory. Editing it changes future notices, not notices already in saved history.
An unreadable, empty, or invalid notice pauses the run before another request:
`execution_error`. The Host does not continue without the requirement.

This byte limit is separate from the model's token-based context
limit; increasing it does not increase the model's capacity.

Every API attempt, including a retry, counts toward `max_calls` and
`max_calls_per_cycle`. SDK automatic retries are disabled; the Host manages
them so every attempt is visible and counted. These settings limit requests and
tokens rather than dollars; provider pricing also affects your spending.

Unknown settings, including unknown names under `[limits]`, are rejected. The
Host validates numeric ranges and rejects booleans in numeric settings.
Model-specific API options remain subject to provider validation.

### API retries

`api_retries` sets how many extra attempts the Host may make after a temporary
failure. The default, `2`, allows up to three attempts at the same request.
Set it to `0` to handle failures yourself.

| Failure | What the Host does |
| --- | --- |
| Connection failure, timeout, HTTP 408, 409, 429, or 500–599 | Retry, subject to retry and call limits. |
| Authentication, permission, invalid-request, or `insufficient_quota` error | Pause without retrying. |
| Returned but incomplete model response | Pause without automatically retrying. |

Retries resend the same request. They do not repeat completed tools. A successful
response restores the retry allowance for the next request. If retries run out,
the Host pauses with `api_error` and keeps the conversation for Resume. If a call
limit prevents another attempt, it pauses at that limit instead.

The wait grows after consecutive failures. `retry_initial_delay` sets the first
wait ceiling; the ceiling doubles up to `retry_max_delay`. The Host chooses each
wait randomly between half and all of that ceiling. A valid `Retry-After` header
sets a minimum wait and may exceed `retry_max_delay`; invalid headers are ignored.
The Host also respects `min_call_interval`, using whichever wait is longer.

Every attempt counts toward call limits. A timeout or connection failure can
leave it uncertain whether the provider processed the request, so retrying may
incur more usage.

Use `--verbose` or Activity to see scheduled retries and delays. Saved events
include error types, status codes, retry decisions, and delays without raw SDK
exception text. Resume uses the current configuration's retry allowance and keeps
the original paused conversation.

### When changes take effect

The Host reads configuration and System instructions when an invocation starts.
It does not reload them between API calls or cycles. Changes to instance inputs
apply on the next fresh **Start**; editing a package template does not replace
files already prepared for an instance.

**Resume** restores the paused conversation and its original instructions.
Current configuration supplies the next invocation's limits and shell settings.
The model, endpoint, worker account and paths, message-role settings, tool
definitions, reasoning, and sampling must still match what the paused session
used. Choose a fresh Start to change reasoning or sampling settings.

Each invocation, including a resume, gets a new call and cycle allowance. The
resumed cycle counts toward `max_cycles`, and minimum call spacing starts afresh.
Completed tools are not run again.

### Graph-linked workspace files

When you initialize from the bundled starting graph, its Turtle `@base` is the
configured worker workspace, with a trailing `/`. A link such as
`<project/notes.txt>` then identifies the same file as `project/notes.txt` in a
shell command started in that workspace. The graph file can be stored elsewhere;
the `@base` declaration determines how relative IRIs resolve.

Imported graphs keep the meanings of their original relative links and any
explicit base declarations. Selecting another workspace does not update links
in prepared inputs or the saved graph. Check the graph's active `@base` when creating file
links. Using `cd` in a shell command changes that command's directory, not the
graph's base. RDF validation does not check whether a linked file exists.

The model can retain detailed material in workspace files and link to them from
the graph. A useful resource can describe a file's path, contents, role and why it
matters, while related findings or procedures link to that resource. The model
chooses its own organization; it can create one resource per file, but need not.

Files persist across cycles. Their contents enter context only when read. A link
alone does not load a file, and automatically recorded execution logs remain
separate from model-authored history. The model chooses what to retain in triples
and what to keep in linked artifacts.

## Execution behavior

### Instance files

An instance's home directory brings together its Operator inputs, saved graph,
workspace, and execution records. You can use separate home directories for
independent instances.

| Packaged default | Operator copy | Purpose |
| --- | --- | --- |
| `system.md` | `<home>/system.md` | Prepared Bootstrap instructions; the original snapshot when a revisioned bundle is selected |
| `process.ttl` | `<home>/initial-graph.ttl` | Starting Process graph; not the live saved state |
| Input revisions | `<home>/.inputs/` | Saved drafts, original initialization inputs and applied instruction bundles |
| `runtime.example.toml` | `<home>/runtime.toml` | Model and execution settings |

The Host also creates the Operator-owned `instance.json` manifest described below.
The Host uses `.execution/` to save the conversation and the bookkeeping needed
to recover interrupted actions.
See [Tool execution and human input](#tool-execution-and-human-input) for message handling.

For preparing or replacing Bootstrap instructions, see [instruction selection](#instruction-selection).
You can read the current Process graph at `<state-dir>/current/graph.ttl`.
`current` is a symbolic link to a saved revision containing the graph and its
metadata. The worker saves the new revision before switching the link to it, so
the previous revision stays active until the new one is ready. Tool results stay
in the conversation; only graph changes create revisions.

Graph appends preserve earlier source. Explicit consolidation
preserves surviving source and message boundaries, including the active base for
later relative IRIs.

### Instance compatibility

`init` creates `instance.json` before writing a new instance’s input files. The
manifest records the instance and state formats, the execution protocol, and the
package versions that created and most recently started it:

| Field | Value and meaning |
| --- | --- |
| `instance_format` | `4` for prepared-file instances; `5` when revisioned starting inputs are initialized or applied |
| `state_format` | `3`, the supported instance state format (revision metadata has its own format) |
| `execution_protocol` | `"graph_tools_v1"`, matching the initialized protocol |
| `created_with` | Package version used when the instance was initialized |
| `last_run_with` | Package version recorded after run preflight succeeds; initially `null` |

These format and protocol values determine compatibility. The package version
does not have to equal `created_with` or `last_run_with`. The Operator owns the
manifest; the model cannot change it through graph edits to bypass these checks.

An unversioned directory containing prepared inputs or active state is refused
without conversion. Unsupported or malformed manifests are also refused. Use
the compatible release that created an older instance; do not add or alter a
manifest merely to bypass the check. Read-only record commands remain available,
and readable graph state can still be inspected without starting model work.

### Host execution cycle

A cycle starts with the retained graph and fixed System instructions. The model
can add statements, request actions, and assess results across several API calls.
Consolidation drops completed exchanges and starts a new cycle from the
retained graph. Stop and wait end the invocation without requiring consolidation.

The initial procedures offer Orient, Act, Review, Preserve and Finish. They remain
model-editable; the Host validates the entry and protocol rather than enforcing
which operation the model follows.

![Initial editable process](images/workflow-entry-760x900.svg)

### System and Process instructions

The Host supplies [Bootstrap instructions](../src/bootstrap_graph/templates/system.md)
and the exchange contract in a fixed developer message. The editable
Process graph is supplied separately. Changing a graph statement cannot change
the Operator’s instructions or grant additional permissions.

The instructions and [exchange contract](../src/bootstrap_graph/templates/exchange-contract.md)
are Markdown. The API registers tools separately and carries their results in the
conversation. Each tool has a [Markdown description](tools.md#tool-descriptions)
loaded from the installed package once per invocation. The Host keeps tool
definitions fixed during the run and checks them before reopening a saved session.

Protect the instruction files against worker writes in a separate-user
deployment. Local execution provides no such filesystem isolation.
See [instruction selection](#instruction-selection) for preparing or replacing instructions.

### Graph entry convention

The Bootstrap instructions direct the model to the current entry operation.
For example:

```turtle
@prefix q: <urn:bootstrap:> .
q:Process q:entryPoint q:Orient .
q:Orient a q:Operation ; q:procedure "Read the purpose and choose work." .
```

The Process graph needs one entry point. In full RDF names, the requirements are:

- `urn:bootstrap:Process` has exactly one `urn:bootstrap:entryPoint` value, an IRI
  identifying the operation to enter.
- That operation is declared as an `urn:bootstrap:Operation`.
- The operation has exactly one `urn:bootstrap:procedure`, a nonempty text literal.

The model can rename or replace the entry operation by updating its definition
and the entry-point target together. Other operations and relationships remain
editable. See [System and Process instructions](#system-and-process-instructions).

### Tool execution and human input

The model can run shell commands, read files through shell, and exchange messages.
See the [tools guide](tools.md#express-understanding-and-take-actions) for inputs and results.

The Host and worker use the selected Python environment. The shell searches that
interpreter's directory first, so the worker can use the installed RDFLib package.
Its environment contains only `PATH`, `HOME`, `USER`, `LOGNAME`, and `LANG`;
it does not inherit Host credentials.

Additional tools must be installed where the worker can use them. Shell scripts
can use browser automation, but no persistent browser tool is bundled. The
workspace is a starting directory, not a filesystem sandbox. See
[deployment](deployment.md) for account boundaries.

Direct CLI runs are non-interactive, including when launched from a terminal.
`request_message` immediately returns `unavailable`; `send_message` remains
recorded and follows the selected console output mode. GUI and HTTP/SSE clients
can exchange messages through the [Host API](api.md). The model chooses what to
retain from an answer.

### Records and progress

New revision and invocation-record directories use the same UTC naming convention:

```text
YYYYMMDD-HHMMSS-ffffff-UUID
```

The six fractional-second digits keep names sortable within a second; the UUID
suffix prevents collisions. Existing directory names and paths remain unchanged.
Revision retention recognizes both dated names and existing UUID snapshot names.

The Host identifies each invocation with a `record.json` file:

| Field | Meaning |
| --- | --- |
| `invocation_id` | Name of this invocation's records directory |
| `instance_home` | Instance directory associated with the run |
| `created_at` | Start time as a Unix timestamp |
| `status` | `running` at startup, then `stopped`, `waiting`, or `paused` when the run ends normally |
| `resume_source` | Records path supplied with `--resume`, or `null` for a fresh run |
| `finished_at` | End time as a Unix timestamp, added when the run stops or pauses |

Interrupted invocations remain marked `running` and are kept for inspection.

A run can create several graph revisions or none. Revisions saved during a run
record its `invocation_id`, so you can connect a graph change to its execution
records. A later run may read that revision without changing the identifier. A
save outside a Host invocation may omit it.

Events identify the graph revision at cycle start and after saves. `state_ready`
records initial state preparation. Match a `tool_requested` event’s `tool.call_id`
to the corresponding `tool_result` event’s `call_id`. A tool can return a result
without changing the graph.

The terminal prints the invocation's records directory at startup and its final
status when it ends, whether or not you use `--verbose`. In that directory:

- `events.jsonl` records API request bodies, model responses and usage, graph
  submissions, actions and results, cycle boundaries, and stopping or pausing
  reasons.
  See [Activity events](#activity-events) for event names and fields.
- `checkpoint.json` records the status, pause reason, instructions, presentation
  settings, and a copy of the execution session. The session includes conversation
  history and identifies the saved graph by revision, digest, and base IRI.
  Resume also needs the matching session in `.execution/` and the worker’s
  saved graph. Copying the checkpoint alone is insufficient.

Saved sessions use recovery version 2 and checkpoints use `state_format=3`.
The Host checks their structure before starting work and refuses unsupported or
malformed files without converting them.

If a result was saved but its journal entry was interrupted, recovery appends the
missing completion events to the original journal before new work begins. It does
not rerun the action. Missing, partial, or conflicting journal evidence stops
recovery for inspection; the Host does not overwrite that evidence.

These files can contain task data and human answers. They belong to the instance,
not the distributed package. API credentials are not intentionally logged.

You can choose how much console output to see and whether it is formatted for
reading or for another application:

| Arguments | Output on stdout | Output on stderr |
| --- | --- | --- |
| Neither flag | Public model text, when present, followed by the final JSON result | Records path and diagnostics |
| `--verbose` | Final JSON result | Readable progress, public model text, records path, and diagnostics |
| `--json` | Final JSON result only | Records path and diagnostics |
| `--verbose --json` | Live events as JSON Lines, followed by a `result` event | Records path and diagnostics |

No CLI output mode prompts for terminal input. With `--json`, argument errors
print an object containing `status: "error"` and `error.type` / `error.message`,
then exit with code 2. Operational errors use the same object and exit with code 1.
An unfinished run that pauses also exits with code 2, but its result has
`status: "paused"` and a reason rather than an argument-error object. Read the
result before deciding whether to Resume.
For a streaming run, an error object can follow earlier journal events. An
inspection stream can likewise end with an error after earlier valid events.

Readable verbose output summarizes cycle and API activity, tool requests, shell
output, revisions, and stopping reasons. It shortens long previews; full graphs
and raw responses remain in the saved events.

With `--verbose --json`, the Host writes each saved journal event to stdout as
one complete JSON object on one line, in the same order as `events.jsonl`. Newlines
inside text are escaped, so a multiline tool result still occupies one JSON line.
The console events are not shortened: they include the same request bodies, instructions, graph
text, responses, tool results, and human answers as the saved records.

The last console line has `event: "result"`, a `time` timestamp, and the final result
fields: `status`, `reason`, `calls`, `cycles`, `home`, and `records`. If the run is
interrupted, its JSON result uses `status: "interrupted"` and omits `cycles`.
This final summary is console output only; it is not added to `events.jsonl`.
Using `--json` alone returns the final result without the event label or timestamp.
Configuration or startup errors use the JSON error object described above and
may end the command before a final run result is available.

You can pipe the live JSON to another program. For example, `tee` saves a copy
while leaving the events visible in the terminal:

```bash
bootstrap-graph run --local --home .bootstrap --verbose --json | tee live-events.jsonl
```

Closing a viewer stops console output; it does not stop the run or its saved
logging. The run continues until it completes, pauses, or is interrupted.

### Completed and paused cycles

A run can take many actions within one cycle. Consolidation starts a new cycle
from the retained graph without completed exchanges.
The model can stop or wait without consolidating first. Limits or API
failures can pause unfinished work.

Use **Resume** only for a supported saved pause. It checks the recorded model,
endpoint, worker identity, workspace and state paths, graph revision, exact
source, and base. Resume also checks the saved conversation, instructions,
and presentation settings. See the [tool recovery guide](tools.md#continuation-roles-and-recovery).

Moving the workspace or state directory prevents automatic resume.
Unsupported or uncertain checkpoints remain available for inspection, but cannot
be resumed automatically. The Host does not convert an instance or replay an
uncertain action to make it continue.


## Starting inputs

Use **Configuration → Starting inputs** to expand and inspect Purpose, System
instructions, the exchange contract, and the starting Process graph. All four
are editable before initialization. The starting graph and Purpose become
read-only afterward; the Graph tab shows the separate, evolving graph.

**Save draft** keeps edits without changing the applied instructions. Invalid
Turtle can be saved, reopened and corrected. **Validate inputs** checks syntax,
the entry-point contract and nonempty instruction text. A Purpose edit updates
the Turtle draft and may normalize its formatting; a valid graph edit updates
the displayed Purpose. A missing or ambiguous Purpose is shown as unavailable.
Validation does not establish that an edited exchange contract accurately describes
the implemented protocol. Tool definitions are visible but read-only.

After initialization, **Apply instructions for next Start** applies the reviewed
System and contract together. Their earlier revisions and original starting inputs
remain saved. **Resume** uses the paused run's saved instructions. A pending input
draft must be applied or discarded before a new Start. **Discard saved draft**
reloads the applied inputs; **Load defaults** saves a new draft for review and
leaves an initialized starting graph untouched.

Unsaved browser edits are protected by a discard confirmation when switching
instances or reloading. If another client changes the selection, this tab keeps
its unsaved edits under the original instance and restores them when you return.
Save a draft to retain it across page reloads. Expanders
show whether their text is editable; read-only contents can still be copied.

The command-line workflow uses JSON bundles with four text fields: `system`,
`contract`, `graph`, and `base_iri`. The base is an absolute fallback IRI;
an explicit Turtle `@base` takes precedence. Reads and previews do not create
an instance, contact a model, or require an API key.

```bash
bootstrap-graph inputs --home ./example --local --json > inspection.json
jq '.inputs' inspection.json > starting-inputs.json
# Edit starting-inputs.json, then validate it without saving:
bootstrap-graph inputs --home ./example --local --action validate \
  --input-file starting-inputs.json --json
# Bind a save to the digest of the inputs you inspected:
bootstrap-graph inputs --home ./example --local --action save \
  --digest "$(jq -r .digest inspection.json)" \
  --input-file starting-inputs.json --json > saved.json
bootstrap-graph inputs --home ./example --local --action initialize \
  --digest "$(jq -r .digest saved.json)" --json
```

Use `--local` only for same-user operation. Separate-user deployments use their
configured worker account instead. `--input-file -` reads a JSON bundle from
standard input. `inputs --help` lists operations. `preview --purpose` is written
as `inputs --action preview --purpose 'New purpose' --input-file starting-inputs.json`;
it returns synchronized inputs without saving them. Extract the returned `inputs`
object before passing it to `save`.

`inputs --input-revision SHA256` reads one saved instruction revision without
applying it. The GUI exposes the same read-only inspection under **Saved
instruction revisions**.

`apply`, `reset`, and `discard` also require the latest digest. `apply` requires
an initialized instance. `save` accepts invalid drafts and reports `valid: false`;
CLI validation returns exit status 1 for invalid inputs, including a saved invalid
draft. Read the JSON result to distinguish a saved draft from a failed mutation.
A stale digest is rejected without replacing the draft. Mutations require an idle
instance and use its lock. If initialization is interrupted, inspect and retry
`initialize` with the current digest; it recovers the frozen initialization inputs.

To create another instance, use `--action clone --target ./another-instance`
with the inspected digest. The target must not exist. It receives only a saved
input draft, not runtime settings, credentials, state, files or messages. File-link
bases are preserved, so a copied draft may still refer to the original workspace.
Review the base and links explicitly. Inspect and initialize the new directory
separately. Repeating a clone against an existing target fails rather than merging
it; inspect that target if the previous acknowledgement was lost.

The Operator-owned `.inputs/` directory stores drafts, immutable initialization
inputs and digest-addressed instruction revisions. Preserve it in instance backups.
Run configuration events record the exact assembled instructions and their input
revision; paused runs additionally retain their execution checkpoint. Existing
prepared-file instances remain usable without conversion. Once a revisioned bundle
is selected, use these interfaces to edit it: changing the original `system.md`
snapshot does not replace the selected instructions.

Initializing or applying a revisioned input bundle marks the instance as requiring
a revision-aware Host (instance format 5). Older releases refuse that format
instead of silently ignoring the selected instructions. Inspecting a prepared-file
instance does not change its format or instructions.
