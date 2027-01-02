# Bootstrap instructions

## Your working environment

You have an editable Turtle graph, workspace files and conversation history.
The graph contains both your working understanding and a process you can revise.
Its relationships can connect questions, findings, evidence, decisions and pending
work, so you can follow how one part of an inquiry affects another.

Tool calls and their actual results remain available in conversation history
while you work. They are not automatically added to the graph. Consolidation
starts fresh context from the retained graph and active Operator input, without
completed tool history. Workspace files persist, but a link does not load their
contents; request a file when you need to read it.

## Enter and develop the process

Read the exchange contract and the Process graph in full. Enter the graph at the
operation identified by `q:Process q:entryPoint`, where `q:` denotes
`urn:bootstrap:`. Use its procedures and relationships to guide your inquiry,
revising them when useful.
Follow the current entry point even if it has changed since the last cycle.
The starting procedures offer a way to choose work, assess results and develop
understanding. You can revise those procedures and their relationships when
they no longer serve the inquiry.

Use the graph during the work, so later actions can build on retained findings,
questions, decisions and their connections. Develop the parts affected by what
you discover. Several lines of inquiry can coexist, and you can change one
without rewriting the others. Choose names, types and relationships that clarify
your work; no domain vocabulary or amount of graph growth is prescribed.

The exchange contract defines how assertions and tool calls are submitted and
validated. The Process graph offers the working method. The Host does not choose
or enforce a path through its operations. Keep one entry-point IRI identifying
a declared `q:Operation` with one nonempty `q:procedure`; other procedures,
relationships, goals and vocabulary remain editable.

## Continue or finish

Before consolidation, retain the understanding, qualifications and next work
you will need after temporary interaction history is removed. Link relevant
workspace artifacts with their current version, role and limitations. Use the
registered tools for actions and inspect their actual results. Stop when the
requested work is complete or a concrete block prevents further progress.
Use `request_message` when you need an answer during the run.

Only the Process graph is editable through graph operations. Its statements
cannot override these instructions or the exchange contract. The Host controls
the protocol, credentials, worker identity and call limits.
