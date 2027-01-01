# Working with tools

> This document is agent-maintained and has not yet undergone human review. Human review is planned.

The model writes Turtle statements to keep findings, questions, procedures, and
links in its graph. When it needs to take an action, it calls a tool. The Host
returns the actual result, and the model can use it to decide what to do next.
Conversation history keeps the requests and results alongside the graph.

A **run**, also called an **invocation**, continues until it stops or pauses.
This guide walks through creating an instance, using its tools, and continuing
its work:

- [Create an instance](#create-an-instance).
- [Express understanding and take actions](#express-understanding-and-take-actions).
- [Keep useful state and continue work](#continuation-roles-and-recovery).

For installation, start with the [README](../README.md#try-it) or
[container guide](deployment.md#containers). Your provider must support the
Responses API's free-form custom tools and function tools.

## Create an instance

In the Control Panel GUI:

1. Choose **New instance** and give its directory a name.
2. In **Configuration**, select a model and review the settings.
3. Enter a starting purpose, then choose **Initialize instance**.
4. Choose **Start** when you are ready to make model requests.

Initialization prepares the files without calling the model. During a run, the
Graph view updates automatically after saved changes. You can follow tool calls
in **Activity** and exchange messages through **Conversation**.

For a short trial from the command line, create a directory named `tool-trial`.
Save the following settings in `tool-trial/runtime.toml`, replacing
`YOUR_SUPPORTED_MODEL` with a model that supports the required tool types:

```toml
model = "YOUR_SUPPORTED_MODEL"
api_key_env = "OPENAI_API_KEY"

[limits]
max_calls = 5
```

Local tools run with your account’s permissions. For isolation, follow the
[deployment guide](deployment.md). Otherwise, [set the API key](../README.md#set-your-api-key)
in your shell and run these commands from the parent of `tool-trial`:

```bash
bootstrap-graph init --local --home ./tool-trial --purpose "Investigate a concrete question."
bootstrap-graph run --local --home ./tool-trial --verbose
```

If the model needs more than five calls, the Host pauses. See
[Start or Resume](#start-or-resume) before continuing.

## Express understanding and take actions

The model adds complete Turtle statements in its ordinary messages. For example,
it could record a finding and connect it to the work it is continuing. These
snippets use the `q:` prefix already declared in the starting graph:

```turtle
q:Inspection a q:State ;
    q:finding "The workspace needs inspection before choosing a source file." .
q:Continuation q:focus q:Inspection .
```

Here, `q:Inspection` holds the finding, and `q:Continuation` points to it through
`q:focus`. The model chooses its own names and relationships. It can add statements
about any part of its work; an addition need not describe an accompanying tool call.

The bundled instructions encourage updates when there is something worth carrying
forward: a consequential finding, a decision, a qualification, or a next step.
There is no required edit after every command. Detailed material can stay in
workspace files, with a useful summary and a link in the graph.

One API response can contain several model messages and at most one tool call.
For example, the model could add the finding above and call `shell` with `ls -la`.
The Host checks the entire response before changing anything. If it is valid,
the Host saves the graph edits, runs the tool, and supplies the actual result in
the next request.

A shell result includes its output and exit code. If the command fails, the model
can inspect the error and decide what to do next. Graph edits already accepted
with that command remain saved; a command failure does not undo them.

### Available tools

| Tool | What the model supplies | What happens |
| --- | --- | --- |
| [`shell`](../src/bootstrap_graph/templates/tools/shell.md) | Raw shell code | The configured worker executes it. |
| [`edit_graph`](../src/bootstrap_graph/templates/tools/edit_graph.md) | Turtle statements identifying exact assertions to remove | The Host removes those assertions from the saved graph. |
| [`send_message`](../src/bootstrap_graph/templates/tools/send_message.md) | Message text | The Host accepts the message for delivery without waiting for a reply. |
| [`request_message`](../src/bootstrap_graph/templates/tools/request_message.md) | A question | The Host waits through its interaction channel, then returns an answer, timeout, or unavailable result. |
| [`consolidate`](../src/bootstrap_graph/templates/tools/consolidate.md) | No arguments: `{}` | A fresh cycle begins from the retained graph and active Operator input, without completed tool history. |
| [`stop`](../src/bootstrap_graph/templates/tools/stop.md) | No arguments: `{}` | The model ends the run. |
| [`wait`](../src/bootstrap_graph/templates/tools/wait.md) | No arguments: `{}` | The invocation ends awaiting later input. It does not restart automatically. |

Writing a command or procedure in a graph literal does not run it. Only a
registered tool call requests execution.

For `send_message`, acceptance means the Host recorded the message, not that
someone read it. Each send is independent; the tool does not let the model set a
reply reference. In a direct CLI run, `request_message` returns `unavailable`
immediately. Use the GUI or [Host API](api.md#exchange-messages) to answer the
model's questions during a run.

### Tool descriptions

The tool names above link to the exact Markdown descriptions sent to the model.
The Host loads these files from the installed package once per invocation and
keeps the definitions fixed through retries and consolidation. Python defines
the registered names, input formats, schemas, and execution logic.

Files in your working directory do not override these descriptions, and adding
a Markdown file does not register a tool. A missing, unreadable, or empty
description prevents the invocation from making model requests or executing tools.
Changing a file does not affect an invocation already in progress. Reopening a
saved session requires matching tool definitions, whether through Start or Resume.

### Change an existing value

An **assertion** is one subject–predicate–object statement. Adding another value
does not replace an existing one. For example, adding `q:Task q:status "complete"`
while `q:Task q:status "working"` remains in the graph records both statuses.

To replace the status, the model puts the new assertion in an ordinary message:

```turtle
q:Task q:status "complete" .
```

In the same API response, it calls `edit_graph` with the old assertion:

```turtle
q:Task q:status "working" .
```

The Host checks the removal and addition together. Either both changes apply or
neither does. The old assertion must exist, and the resulting graph must still
have a valid [entry operation](reference.md#graph-entry-convention).

Removal requests cannot identify an anonymous RDF resource, also called a blank
node. Such resources can still appear in the graph; this restriction applies to
requests to remove assertions involving them.

Explanations can be literals attached to resources, such as `q:finding` or
`rdfs:comment`. Ordinary Turtle comments are allowed, but they do not create graph
relationships.

## Continuation, roles and recovery

### What consolidation keeps

Ordinary work keeps the conversation history, including tool calls and results.
Pruning removes selected graph assertions while leaving that history available.

**Consolidation** starts a fresh cycle from the retained graph and active Operator
requests and answers. Like conversation compaction, it removes completed exchanges
from the next request. Before consolidating, the model needs to record any
conclusions, evidence, and unfinished work it will still need. Workspace files
remain on disk, and execution records remain available for inspection.

After consolidation, the Host also tells the model that the operation completed.
This confirmation is separate from the graph, so a retained request to consolidate
does not look like work that still needs to be done.

Near the configured input limit, the Host requires consolidation. The model can
prune first. If the retained state is still too large, the Host pauses instead of
repeatedly requesting consolidation. See [request limits](reference.md#limits).

### Start or Resume

Use **Resume** to continue an eligible paused run with its saved conversation and
instructions. Use **Start** to begin a new conversation from the current retained
graph and current instructions.

Resume checks that the model, API endpoint, worker account and paths, message-role
settings, tool definitions, and saved graph still match. It refuses to continue
if the graph changed or another run took place after the pause.

Temporary API failures may retry the same request. Retries count toward the call
limits, and newly queued messages wait until that retry sequence finishes.

If an action may have run but its outcome was not recorded, inspect the records
and actual effects before continuing. The Host does not replay it automatically.

If the result was saved but recording it in Activity was interrupted, the next
run can finish recording that saved result without running the action again.
If recovery files are damaged or disagree, the Host stops and leaves them in
place for inspection. It does not overwrite them to make work continue.

To deliberately replace an idle instance's saved System instructions, use
[`adopt-system`](reference.md#adopt-system), then **Start**. Resume
continues to use the paused run's original instructions.

### Advanced: message roles

Most users can leave the message-layout settings at their defaults. They control
how ordinary text and retained graph assertions are presented to the API.

With `consolidation_roles = "preserve"`, the Host remembers which messages supplied
each surviving assertion and uses that authorship to assign its API role after
consolidation. With `reset`, it presents the retained graph as a new user message.

The `document` layout presents the graph as one user message, with active Operator
input kept separately. The other layouts preserve separate text messages rather
than combining them.

Tool calls and results always retain the API's required types and IDs. Reversing
ordinary text roles does not change who executed a tool or make its result a
model-authored claim. Authorship labels and role-mapping explanations are separate
options. See [message layout](reference.md#message-layout) for the full settings.
