# Instance state and worker isolation

[Maintenance](../MAINTENANCE.md) · [Deployment guide](../../docs/deployment.md)

Check initialization in `cli.py` and `instance.py`, worker requests in
`executor.py` and `worker.py`, and retention in `archives.py` and `records.py`.
For changes to these boundaries, start with `test_operator_inputs.py`,
`test_instance.py`, `test_worker_setup.py` and `test_retention.py` in `tests/`.

## Identity and filesystem boundary

The Host owns Operator inputs, instance.json, the instance lock, protocol
recovery metadata, and execution records. The worker owns revision state and its workspace. Production uses root
plus a fixed unprivileged worker through `runuser`; local mode has no user isolation.
Keep the installation, interpreter, import paths, and Host working directory outside
worker-writable locations. Use isolated Python invocation in production.

Launch the fixed trusted worker with an allowlisted environment. Do not pass API
credentials to it. Do not resolve worker-owned snapshot paths or read external
`--graph` sources with Host privileges. The Host may read its own prepared
`initial-graph.ttl` and pass that text to the worker for validation.

Keep automatic Host records private. Model-authored history in the graph or linked
workspace artifacts is allowed. Preserve raw records and original paths when
reviewing or relocating an instance; do not rewrite them to fit an interpretation.

`--worker-user` is an init/server default for new configuration, never a run-time
identity override or an edit to existing configuration. Both GUI and CLI share
prepare_inputs. Root initialization may provision missing direct children of a
protected root-owned home using directory FDs and O_NOFOLLOW. Change ownership
only on newly created directories; never recurse, open existing worker-owned
contents, or provision arbitrary external paths. Keep runuser resolution limited
to trusted /usr/bin/runuser and /usr/sbin/runuser locations.

## State and initialization invariants

Validate worker state on reads and writes. Preserve atomic revision updates,
revision conflict checks, and the entry contract: `urn:bootstrap:Process` has one
IRI `urn:bootstrap:entryPoint` targeting a declared Operation with one nonempty
procedure. Remaining topology and procedures are model-editable. The Host does
not enforce traversal or require a particular graph-development edit.

Bind every submission to the model-visible saved revision, source digest and base.
Keep worker CAS checks and Host transaction recovery; never authorize an unseen
edit by reading the latest revision after the request. Check `Runtime.advance`.

`init` exposes Operator inputs without active state or API calls; `--purpose`
is init-only. `run` requires prepared configuration and instructions, plus the
prepared seed when state is absent. Never copy defaults or repair missing inputs
during `run`; direct the Operator to `init`. `run` initializes missing active state
from the reviewed seed before execution. Preserve existing inputs and active state; seed
edits must not replace developed state. Check for missing state under the worker
identity and distinguish absence from damaged or legacy state. Preserve source
base IRIs when copying validated graph text. Do not reconstruct an original seed
from developed state.

New bundled Process seeds use the configured worker workspace's directory IRI
as their default base, so relative file IRIs agree with initial shell paths.
External and local graph imports preserve their source-relative meanings and
explicit base declarations. Do not rebase prepared inputs or developed state
when a workspace setting changes. Keep the URI's trailing slash and use as_uri()
to encode spaces and other path characters.

## Revision and record retention

Prune snapshots only after a durable revision commit, under the worker state lock.
Keep the current revision and nearest available parents; never use timestamps to
choose ancestry. `max_revisions` is Operator-controlled (0/unlimited by default).
A cleanup failure returns `retention_warning` on a successful save, not a failed
update. Do not prune model-authored graph content, workspace files, or Host records.

New archive IDs use UTC microseconds plus a UUID. Retain existing paths and support
UUID snapshot names in pruning. Record retention is Host-side and instance-scoped;
`max_records` defaults to 0/unlimited. Prune only identified, closed invocation
records after stop/pause, preserving current records, direct resume sources, and
active invocations. Unknown records are not deletion candidates. Cleanup failures
must not change the run outcome. Keep invocation provenance in revision metadata,
not in the editable Process graph.

## Stored formats

Keep the compatibility checks for these independent records distinct.
The execution protocol is fixed; runtime configuration has no protocol selector.

| Record | Current format | Implementation |
| --- | --- | --- |
| Operator-owned `instance.json` | `instance_format=4` (prepared files) or `5` (revision-aware inputs), `state_format=3`, protocol `graph_tools_v1` | `instance.py` |
| Worker revision | `metadata.json` has `format_version=2`, paired with `graph.ttl` | `worker.py` |
| Execution session | Version 2, including pending journal publication | `recovery.py`, `execution.py` |
| Invocation checkpoint | `state_format=3`, `history_format="graph_tools_v1"` | `runtime.py`, `recovery.py`, `resume.py` |
| Source spans | Version 4 | `message_layout.py` |

Create the regular manifest under the instance lock before writing inputs.
`created_with` and `last_run_with` record provenance. Reject missing, malformed
or incompatible manifests on execution without changing inputs or state.
Do not infer a manifest from an old instance. Preserve read-only record and
graph inspection where the data remains readable.

Validate session and checkpoint structure before reading their fields or preparing
new state. Unsupported formats and malformed files are refused, never rewritten
or adopted. Keep the format constants in `recovery.py`; the recovery format is
independent of the worker revision and source-span formats.

System adoption replaces Operator instructions only for a compatible initialized
instance; it does not convert state or an unsupported instance.

System instructions use nonempty Markdown in `system.md`. Reject unsupported
prepared instruction formats without converting or replacing them.
Check CLI and GUI readiness together. Resume uses saved instructions even if
the Operator subsequently edits the file.

Source-preserving edits use RDFLib parser hooks in `graph_source.py` and
`source_edit.py`. Keep the RDFLib major-version bound and run source-preservation
and provenance tests when updating it; comment and statement boundaries depend
on those parser hooks.


## Starting-input drafts and instruction revisions

`inputs.py` owns CLI/API/GUI draft operations. `.inputs/draft.json` is inert and
may contain invalid Turtle. Only validated bundles can initialize or apply.
The initialized graph and Purpose are frozen. `initial.json` preserves the original
bundle; `revisions/<sha256>.json` stores immutable instruction bundles, selected
through a single atomic `selected.json` pointer (format 1). Keep this directory
Host-owned, private and outside worker write access. Include it in backups.

`initializing.json` freezes initialization before writing prepared files. Retry
initialization explicitly after an interruption; never run while that transaction
is incomplete or substitute a newer draft. Existing prepared files cannot be
replaced during recovery. The graph seed carries its explicit base. Purpose
normalization preserves the parser's effective base, including custom imports.

Mutations take the instance lock and compare the inspected input digest, which
also includes runtime text. Reads and previews do not create state or credentials.
Instruction saves preserve the previous revision, apply on Start, and do not
rewrite the original snapshots. Resume keeps saved instructions and their revision
attribution. Legacy prepared files remain supported; run events archive exact
inputs without silently selecting a new bundle. Keep model tool definitions fixed
and read-only through this interface.

Cloning copies only a selected input draft into a nonexistent directory, preserving
its source IRI base. It does not copy runtime settings, credentials, worker files,
execution history or the evolved graph. Do not silently rebase links into another
workspace. Resolve a lost clone acknowledgement by inspecting the target.

Input inspection never changes an instance format. Explicit initialization or
application of revisioned inputs selects manifest format 5, which older Hosts
refuse. Format 4 prepared-file instances remain readable/runnable in the new
Host. Do not promote a manifest merely to inspect it or archive run evidence.
