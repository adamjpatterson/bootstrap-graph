# Source map

[Maintenance guide](../MAINTENANCE.md) · [GUI terminology](gui-terminology.md)

Paths are relative to [src/bootstrap_graph](../../src/bootstrap_graph/).

- `__init__.py`, `__main__.py`: package version and module entry point.
- `sampling.py`: provider sampling controls; `provider_tools.py` prepares the actual conversation.
- `progress.py`, `failures.py`: console output and failure classification.
- `cli.py`: commands, input selection, initialization, and Operator System input replacement.
- `instance.py`: Operator-owned manifest initialization, compatibility checks, and run-version recording.
- `records.py`: read-only invocation listing, event filtering, and summaries.
- `runtime.py`: provider adapter, shared messaging services, checkpoints, and event journal.
- `execution_errors.py`, `resume.py`: context conflicts and eligible pause reasons.
- `recovery.py`: saved-session and checkpoint validation, format versions and journal-publication records.
- `graph_presentation.py`: insertion-ordered RDF parsing support.
- `source_edit.py`: source-preserving consolidation and localized exact-triple removal.
- `message_layout.py`: Host-owned source-span provenance, presentation settings and selected-role explanation.
- `graph_source.py`, `source_edit.py`: Turtle parsing and source-preserving edits.
- `provider_tools.py`, `graph_edits.py`, `conversation.py`, `execution.py`: provider tools, graph edits, retained history and tool execution.
- `human.py`, `messaging.py`: direct-run callbacks and delivered message IDs.
- `defaults.py`: local overrides and packaged templates.
- `retries.py`: retry classification, header parsing, and exponential backoff.
- `diagnostics.py`: allowlisted, bounded provider error fields with credential redaction.
- `web.py`, `interaction.py`, `viewer.py`, and `web_assets/`: TCP control panel, human inbox, and embedded viewer.
- `inputs.py`: revision-bound starting-input drafts, initialization recovery, instruction revisions and input-only cloning.
- `configuration.py`: form schema and lossless TOML previews through TOML Kit.
- `endpoints.py`: URL validation, normalization, and explicit endpoint selection.
- `archives.py`: UTC archive naming and Host-owned record retention.
- `activity.py`: bounded journal previews, historical pages, and digest-bound exact event retrieval.
- `executor.py`: worker identity and dispatch.
- `worker.py`: graph validation, revision storage, and shell execution.
- `templates/`: bundled instructions and Process seed; `templates/tools/` contains the seven model-facing tool descriptions.

## Public documentation

- [Operator reference](../../docs/reference.md)
- [API guide](../../docs/api.md)
- [Tools](../../docs/tools.md)
- [Deployment](../../docs/deployment.md)
