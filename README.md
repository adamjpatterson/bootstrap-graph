# Bootstrap Graph

An experimental autonomous agentic architecture that represents both **process** and **state** as a mutable graph in the LLM’s context window.

## Table of contents

- [Introduction](#introduction)
- [How it works](#how-it-works)
- [Try it](#try-it)
- [Experiments to try](#experiments-to-try)
- [Where everything lives](#where-everything-lives)
- [Agent-first interfaces](#agent-first-interfaces)
- [Read more](#read-more)
- [Security](#security)
- [Related work](#related-work)
- [Development](#development)
- [License](#license)

This document is human-curated and written for human readers. Other documents in this repository may be processed more effectively using an agent. Agent-centric development instructions are maintained separately in [.agents/MAINTENANCE.md](.agents/MAINTENANCE.md).

## Introduction

Bootstrap Graph represents both **instructions** and **state** as a connected graph in the model’s context window, using [RDF](https://www.w3.org/RDF/) serialized in [Turtle](https://www.w3.org/TR/turtle) format.

**The model expresses its retained understanding in Turtle.** It adds graph statements through ordinary messages and requests actions through registered tools. Commands and their actual results remain in tool history until the model [consolidates the graph](#concept-consolidation).

The model can revise both the _process_ (instructions) and the state (data) stored in the graph. It can request actions such as running a command, reading a file, or exchanging messages. As it works, it can connect findings, revise procedures, and choose when to consolidate the retained graph into fresh context.

### The Control Panel GUI

The Control Panel GUI lets you explore an instance’s graph, follow its activity, and exchange messages with the model.

The graph viewer below shows the neighborhood of the model-defined `ScopeImplementationAssessment` node.

[![Bootstrap Graph control panel showing the instance tree, a selected graph assessment with connected evidence, and the Conversation sidebar.](docs/images/control-panel-graph-assessment.png)](docs/images/control-panel-graph-assessment.png)

### Concepts

<a id="concept-operator"></a>

**[Operator](https://en.wikipedia.org/wiki/Deus_ex_machina)**: the [agent](https://en.wikipedia.org/wiki/Software_agent) or [human](https://en.wikipedia.org/wiki/Human) running the application.

<a id="concept-host"></a>

**[Host](src/bootstrap_graph/execution.py)**: the executor that loads the graph into the model's context window and carries out its selected actions.

<a id="concept-bootstrap-instructions"></a>

**[Bootstrap instructions](src/bootstrap_graph/templates/system.md)**: the Operator’s Markdown instructions for entering the **[Process graph](src/bootstrap_graph/templates/process.ttl)** and developing it over time.

<a id="concept-exchange-contract"></a>

**[Exchange contract](src/bootstrap_graph/templates/exchange-contract.md)**: the Markdown instructions for graph edits and tool calls.

<a id="concept-system-instructions"></a>

**[System instructions](docs/reference.md#system-and-process-instructions)**: the **[Bootstrap instructions](#concept-bootstrap-instructions)** and **[Exchange contract](#concept-exchange-contract)** supplied by the **Host**. They stay fixed during a run.

<a id="concept-process-graph"></a>

**[Process graph](src/bootstrap_graph/templates/process.ttl)**: a model-editable graph containing its procedures, knowledge, goals, and retained state.

<a id="concept-process-instructions"></a>

**[Process instructions](#process-instructions)**: model-editable procedures encoded in the **[Process graph](src/bootstrap_graph/templates/process.ttl)** that guide its workflow.

**[Instance](docs/reference.md#instance-files)**: one **[Process graph](src/bootstrap_graph/templates/process.ttl)**, its saved revisions, **System instructions**, and associated files and execution records. Each instance has its own directory.

**[Cycle](docs/reference.md#host-execution-cycle)**: a period of work starting from the retained graph. The model can take several actions and add graph statements before [consolidating](#concept-consolidation), stopping, or waiting for input.

<a id="concept-consolidation"></a>

**[Consolidation](#pruning-and-consolidation)**: starting a fresh cycle from the retained graph and active Operator input. It serves a similar purpose to conversation compaction: keeping useful state while removing completed tool history from context. Before consolidating, the model records what it needs to carry forward in the graph or linked files. Workspace files and execution records remain on disk.

## How it works

The graph contains nodes that define operations and nodes that store state. The **[Bootstrap instructions](#concept-bootstrap-instructions)** direct the model to follow `q:Process q:entryPoint` in the **[Process graph](src/bootstrap_graph/templates/process.ttl)**. The initial entry point is `q:Orient`. The model can change it as the process develops.

### One exchange

1. The **Host** supplies the model with its graph and conversation history, alongside the fixed **System instructions** and [available tools](docs/tools.md#express-understanding-and-take-actions).
2. Ordinary model messages add complete Turtle statements to the working context. One API response can contain several messages and at most one tool call.
3. The **Host** validates the complete response and saves accepted graph edits before executing any requested tool call.
4. If a tool was called, the **Host** includes its result in the next model request. For a shell command, this includes its output and exit status, including any reported error. The model can assess the result, update its graph, and choose its next action.

New graph statements stay at the tail. They can concern any part of the inquiry; they do not have to describe the accompanying command.

### Pruning and consolidation

**Pruning** removes selected graph statements. It can replace an obsolete finding or remove information the model no longer needs, without discarding tool history or starting a new cycle.

**[Consolidation](#concept-consolidation)** starts a fresh cycle. The **Host** retains the graph and active Operator input, preserves surviving assertion roles, and discards completed tool history from context. Files and execution records remain on disk.

The model chooses when to consolidate and what to retain. Near the configured input limit, the **Host** requires consolidation before work can continue.

### Process instructions

<img src="docs/images/workflow-entry-760x900.svg" alt="Initial editable process: Orient, Act, Review, Preserve, and Finish; consolidation starts a fresh cycle through the Host" align="right" width="380" height="450">

The model’s **[Process instructions](#concept-process-instructions)** are encoded in the editable **[Process graph](src/bootstrap_graph/templates/process.ttl)**. They offer a starting framework for choosing work, assessing results, and retaining what matters. The model can revise those procedures and their relationships as its work develops.

Process instructions include a starting purpose. This is the initial goal of the instance. You can set the starting purpose using the GUI Configuration panel or the `init --purpose` CLI argument. Either method sets the goal on the `q:Purpose` node in the **[Process graph](src/bootstrap_graph/templates/process.ttl)**. The model may revise its goal.

`q:Orient` follows the current purpose, human input, retained findings, and pending work. `q:Act` requests an available action. `q:Review` assesses the actual result and considers how it affects the inquiry. The model can add findings, qualifications, and connections as it works, and can take further actions before consolidation.

`q:Preserve` organizes what should remain available after interaction history is removed from context. The model can replace obsolete assertions by explicitly pruning them and adding their replacements in the same submission, without requiring consolidation. It chooses what to retain and when to consolidate.

`q:Finish` stops when the work is complete or waits for later input. To ask a question and wait during a run, the model can select `request_message`; `send_message` sends without waiting. The dashed arrow shows the **Host** starting a fresh cycle after consolidation, not a relationship in the **Process graph**.

**NB** These procedures guide the model’s interpretation; the **Host** does not enforce their traversal. Execution identity and call limits remain **Operator** controls.

### What the model can change

| Part                                                                        | Who controls it? | Purpose                                                                  |
| --------------------------------------------------------------------------- | ---------------- | ------------------------------------------------------------------------ |
| **[Process graph](src/bootstrap_graph/templates/process.ttl)**              | Model            | Procedures, relationships, retained knowledge, and pending work          |
| **[Bootstrap instructions](src/bootstrap_graph/templates/system.md)**       | Operator         | Set operating conditions and direct the model to the graph’s entry point |
| **[Exchange contract](src/bootstrap_graph/templates/exchange-contract.md)** | Host             | Specify the submission format and available actions                      |
| **[Configuration](src/bootstrap_graph/templates/runtime.example.toml)**     | Operator         | Model selection, execution identity, and call limits                     |

**These controls depend on deployment security**. The **Host**’s files, configuration,
and credentials must be protected from changes made through the model’s tools.
Local mode (i.e., the `--local` argument) does not provide that isolation.

### System instructions

The **Host** reads the Operator’s [system.md](src/bootstrap_graph/templates/system.md) and appends the [exchange contract](src/bootstrap_graph/templates/exchange-contract.md).

Each tool also has a [Markdown description](docs/tools.md#tool-descriptions) that the **Host** sends with its API definition. Python defines the tool’s input format and execution.

The **Host** supplies these instructions in a developer message. By default, the editable graph starts from [process.ttl](src/bootstrap_graph/templates/process.ttl) in a separate user message. See [message layouts](docs/reference.md#message-layout) and [prompt caching](docs/reference.md#prompt-cache-layout).

<br clear="right">

## Try it

Read the [Security](#security) section and understand the risks of running the application prior to proceeding.

**We strongly recommend running Bootstrap Graph in a container**, because the model can execute shell commands. The [Container deployment guide](docs/deployment.md#containers) explains the setup. The instructions below describe installation directly into a Python environment.

If you launch the control panel directly as a non-root user, the model’s shell
commands run with **your account’s permissions**. They can read, change, or
delete files outside the instance directory wherever your account has access.

### Requirements

- Linux
- Python 3.11+
- an API key for OpenAI or a compatible Responses API service; Bootstrap Graph requires registered free-form custom tools and function tools

### Install Bootstrap Graph

Activate your preferred Python environment, such as a conda environment or venv,
then install Bootstrap Graph:

```bash
python -m pip install bootstrap-graph
```

In the same terminal, change to the directory where you want to work.

### Set your API key

For OpenAI, enter the following in the terminal where you will start the application,
replacing `your-api-key` with your key:

```bash
export OPENAI_API_KEY="your-api-key"
```

In Bash, `export` makes the variable available to applications started from that
terminal. Set it before launching Bootstrap Graph; if the server is already
running, restart it so it receives the key. This setting lasts for the current
shell session.

The [API endpoint reference](docs/reference.md#api-endpoint)
explains how to configure another Responses API service, including OpenRouter,
and choose its API-key environment variable.

### Create a directory for storing graph instances

From your working directory, create a folder for your instances:

```bash
mkdir -p .instances
```

### Open the control panel

```bash
bootstrap-graph --serve --open --browse-root .instances
```

The command starts the server, opens your browser, and prints the panel’s address
in the terminal. The `--browse-root` argument starts the directory tree at
`.instances`, where you can create and open instances.

The interface has three columns: instances on the left, the
graph and other views in the center, and Conversation on the right.

### Create an instance

In the left sidebar, expand folders and select the directory where you want to
keep your instance. You can use **Choose root** to browse somewhere else.
Choose **New instance** and enter a directory name. The application creates that
directory and opens **Configuration** for you to review.

Choose your model, check the API-key environment-variable name, and review the
call and cycle limits. The form asks for the variable’s name, not the key itself.
You can enter a **Starting purpose** to give the model an initial question or task.
If you leave it blank, the default starting purpose asks the model to choose a concrete
question, investigate it, retain what it learns, and develop its process from results.

**Starting inputs** contains expandable editors for Purpose, System instructions,
the exchange contract, and the starting Process graph. You can inspect the tool
definitions there too. Purpose edits update its value in the Turtle draft;
**Validate inputs** checks the graph and shows its effective base for file links.
**Save draft** preserves unfinished edits without applying them.

After initialization, the starting Purpose and graph remain available as
read-only snapshots. You can edit System instructions and the exchange contract
while idle, then choose **Apply instructions for next Start**. Earlier revisions
are retained. **Resume** keeps the paused run’s instructions. Editing the contract
does not change the Host’s supported tools or validation rules.

**Create new instance from these inputs** copies the selected starting inputs
into a new, uninitialized directory. It leaves the original instance intact and
does not copy its evolved graph, workspace, messages, runtime settings or
credentials. Relative file links keep their original base; review them before
initializing the new instance. Agents can use the same workflow through the
[`inputs` command](docs/reference.md#starting-inputs) or [Host API](docs/api.md#starting-inputs).

When you are ready, choose **Initialize instance**. This records the instance’s format
in `instance.json`, saves your settings, and creates the starting input files
without calling the model.

### Open an existing instance

To open an existing instance, select its folder and choose **Open instance**, or
use the **Recent instances** list. Selecting a folder alone does not switch the
active instance.

### Start and observe

**The bundled configuration allows up to 320 API calls per run**, including retries.
If you omit `max_calls` from `[limits]` in a custom configuration, the built-in
limit is 20. For a short first run, try setting **API calls per invocation** to
5 in **Configuration**. The run pauses if it needs more calls. These
[limits](docs/reference.md#limits) do not set a spending cap.

Choose **Start** at the bottom of the **Instance sidebar**. The model begins working
from the instance’s **[Process graph](src/bootstrap_graph/templates/process.ttl)** and can save changes to its knowledge and procedures.

- The **Graph** panel lets you explore the current graph and updates automatically whenever
  a graph revision is saved. You can select nodes, inspect their relationships,
  and use the legend to hide or show node types.
- The **Activity** panel shows model requests, tool calls, and saved revisions as they happen.
  You can expand a row to inspect its details or select an earlier run to review it.

#### Interact with the model

The **Conversation** panel stays visible while you explore the graph or watch Activity. It
shows messages and questions from the model. You can answer a question or queue
information for its next request, including while it is working. When the instance
is idle, you can queue a message before choosing **Start**; queuing alone does not
start a run.

Queued messages enter conversation history as external input; answers arrive
as tool results. The model can connect important information to its work
and retain summaries as graph statements.

### Pause or continue

**Pause** lets an in-flight API request or action finish and saves its outcome
before pausing. When **Resume** is available, it continues from the saved checkpoint.
**Start** begins a new conversation from the retained graph and current instructions.
Buttons are disabled when their actions are unavailable.

Call limits and API errors can also pause a run. You can review its status in
**Activity** before deciding whether to resume or start fresh. The
[pause and resume reference](docs/reference.md#completed-and-paused-cycles)
explains the checks and settings involved.

Closing the browser tab does not stop a run. To shut down the application, return
to its terminal and press Ctrl+C; the **Host** waits for the current request and action
to finish.

The [control panel reference](docs/reference.md#control-panel)
provides more detail about the interface and server options. If you prefer the
terminal or want to automate runs, the [command reference](docs/reference.md#commands)
covers initialization, configuration, execution, and resuming through the CLI.

## Experiments to try

Once you are familiar with the control panel, you can try the following prompts
in **Conversation**. Queue a prompt and choose **Start** when the instance is idle.
For easier comparison, use separate instances or copies made while the instance
is stopped. Inspect the graph before and after each experiment, and use
**Activity** to see what the model actually did.

### Reorganize the graph

```text
Review your graph and reorganize it to better support your current inquiry.
Revise relationships or procedures where useful, then explain what changed
and why.
```

Look for changes to the connections and procedures, as well as the model's
explanation of how it expects those changes to help.

### Prune selectively

```text
Review your graph for material that is redundant, obsolete, or no longer useful.
Prune selectively while preserving what you need to continue, then explain what
you retained and discarded.
```

Compare what remains with the earlier graph. Does it still contain the evidence,
qualifications, and pending work needed to continue the inquiry?

### Work across multiple cycles

```text
Choose an inquiry to work on across several cycles. Consolidate when useful,
retaining what you need for the next cycle. Continue until you can report a
result or explain what prevents further progress.
```

For example, ask the model to investigate a small codebase: inspect its structure,
identify a behavior to check, run a check, and use the result to decide what to
investigate next. Watch how findings in the graph connect to later actions as the
work moves across cycles. The configured call and cycle limits still apply.

## Where everything lives

Each instance lives in the directory you choose. **Initialize instance** creates
`instance.json` and the three input files; the state, workspace, and execution records are created
when the instance runs. For example:

```text
inquiry-01/
├── instance.json            Operator-owned format and package-version record
├── system.md                Operator-editable Bootstrap instructions
├── initial-graph.ttl        Starting Process graph; used only to create state
├── runtime.toml             Your model and execution settings
├── state/
│   ├── current/             Link to the active revision
│   │   ├── graph.ttl        Current Turtle document
│   │   └── metadata.json    Revision ID, parent, and reason
│   └── revisions/           Saved graph revisions
├── .execution/              Host bookkeeping for recovering interrupted actions
├── work/                    Default shell workspace
└── records/                 Logs and checkpoints for each invocation
```

The Host checks the instance’s format and protocol before running it. Package-version
changes alone do not make an instance incompatible. Instances without a supported
`instance.json` need the release that created them; the application does not convert
them automatically. The [instance compatibility reference](docs/reference.md#instance-compatibility)
explains these checks.

By default, the application keeps all saved graph revisions and execution records.
You can limit how many it keeps through the retention settings in Configuration.
The [retention reference](docs/reference.md#revision-retention)
explains how those limits work.

## Agent-first interfaces

Bootstrap Graph is designed for agents as well as human users. An agent can
control the application through the same [Host API](docs/api.md)
used by the GUI, without opening a browser. The [CLI reference](docs/reference.md#commands)
covers unattended runs, and the [inspection commands](docs/reference.md#inspect-invocation-records)
provide structured results for reviewing runs and tracing actions to their outcomes.

## Read more

These agent-maintained guides explain setup, everyday use, and the programmatic interfaces.

- [Working with tools](docs/tools.md): graph statements, tool calls, pruning, consolidation, and recovery.
- [Operator reference](docs/reference.md): commands, arguments, configuration, graph actions, and execution behavior.
- [Host API](docs/api.md): HTTP control, messages, and live activity for other applications and agents.
- [Deployment](docs/deployment.md): container setup, separate-user installation, ownership, and permission checks.

## Security

Bootstrap Graph is an experimental agentic architecture that allows a model to execute
arbitrary shell commands under the configured worker account. These commands are
not sanitized or restricted to an allowlist. The Host allows the model to revise the procedures guiding its work. Depending on the configured message layout, tool output that the model retains in the graph may later be presented at a higher message priority.

**It is not a hardened server app.** Use established deployment tools to provide isolation, authentication, and network protection as needed. Run it in a container without privileged host access or in an isolated virtual machine, exposing only the files and network access needed for the task. Protect the Host configuration from changes through the model’s tools.

## Related work

Bootstrap Graph was inspired in part by Google Research’s [SKILL.state: Scalable Long-Horizon Agent Skills](https://research.google/pubs/skillstate-scalable-long-horizon-agent-skills/).

## Development

Please read the [contribution policy](CONTRIBUTING.md) before opening an issue or
preparing a pull request. Issue reports must be personally reproduced and verified;
unverified automated reports are not accepted.

This is an agent-managed project. Development instructions in
[.agents/MAINTENANCE.md](.agents/MAINTENANCE.md) are to be read by agents and are not intended for human consumption.

## License

[MIT](LICENSE).
