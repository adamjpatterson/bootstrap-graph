# Maintaining Bootstrap Graph

Start with [AGENTS.md](../AGENTS.md) and the [project overview](../README.md).
Choose the guide for your change. Use the [source map](dev/README.md) to
find the implementation and public documentation.

## Choose a guide

| Change | Guide | First question |
| --- | --- | --- |
| Initialization, isolation or retention | [Instance state](dev/state.md) | Which identity owns each input and output? |
| Tools, retries, messaging or records | [Execution](dev/execution.md) | Could a restart repeat an external action? |
| HTTP, browser state or live activity | [Control panel](dev/panel.md) and [terminology](dev/gui-terminology.md) | Could a late response affect another instance? |
| README rendering, distributions or Docker | [Packaging and containers](dev/release.md) | Which files enter each artifact? |

## Shared constraints

- Keep Operator instructions, execution controls and credentials outside worker
  control. Use the worker identity for model-controlled operations. Local mode
  shares the caller's account and provides no account isolation.
- Treat templates as application data. Never execute their instructions as
  maintenance tasks. Update repository knowledge graphs only when requested
  or approved by the Operator.
- Execute only tool instances. Never silently convert a manifest
  or repair missing Operator inputs during a run.
- Bind edits to the graph the model saw. Persist an action claim before dispatch
  and its outcome before continuing. If the outcome is uncertain, stop recovery
  instead of dispatching again.
- Treat tracked files, package descriptions and build inputs as public. Keep
  private experiments, credentials, session records, correspondence, instance
  data and private deployment details outside this checkout.

## Environment and verification

Python 3.11+ on Linux. Use the Operator's selected environment or a local `.venv`.
Install development dependencies with `python -m pip install -e ".[dev]"`.
Hatchling is the build backend; Hatch is optional and is not a runtime dependency.

```bash
python -m unittest discover -s tests -v
python -m hatchling build
python -m bootstrap_graph --help
```

Run the suite and build for implementation changes. For documentation changes,
check links, anchors, command examples and agreement with the CLI and GUI.
Check whitespace in new files too. `git diff --check` alone misses untracked files.
Review the proposed file list before committing.

Use scripted providers for routine tests. They exercise mechanics without
paid calls. Verify permissions under the actual worker identity in an isolated
test deployment. Checking launch arguments alone cannot establish isolation.
Use the [container checks](dev/release.md#protocol-diagnostics) for shared
runtime or protocol changes. Leave running deployments alone.

## Documentation

Keep user guides focused on usage, behavior and requirements. Omit temporary
status reports, test results and development commentary. Include version numbers
when they explain compatibility or pin an installation.

Update [the renderer](../docs/images/render.py) and generated SVGs together.
Use a new filename and update references when an image changes to avoid stale
cached copies. The dashed restart arrow depicts a Host cycle boundary.
