# Packaging and container checks

[Maintenance](../MAINTENANCE.md) · [Deployment guide](../../docs/deployment.md)

Run these checks from the repository root. Packaging and testing do not
authorize publishing a release or changing a running deployment.

## Packaging and publishing

Distribution and executable: `bootstrap-graph`; import: `bootstrap_graph`.
Hatch reads the single version source, `src/bootstrap_graph/__init__.py`, through
`[tool.hatch.version]`. Use `hatch version` to inspect it and `hatch version patch`
or `hatch version minor` to update it. Package metadata derives from that source;
do not add a static version to `pyproject.toml`. Use minor pre-1.0 bumps for
interface changes. New milestone tags use `bootstrap-graph-v<VERSION>`.

Bundle the templates, including every `templates/tools/*.md` description, as
package data. Verify they load from the installed wheel, with no checkout or
working-directory dependency. Keep local README paths relative.
`hatch_build.py` generates the PyPI description from the project homepage
and the main branch. The source build checks local file targets against the
actual archive. Check section anchors separately. Docker builds only a wheel,
so keep the hook in the Dockerfile and the `.dockerignore` allowlist.

Before publication, build from a clean export into an empty output directory.
Inspect the source and wheel file lists and rendered descriptions. List each public maintenance file
individually under `tool.hatch.build.targets.sdist.include` in `pyproject.toml`.
Do not include the entire agent directory. Keep research notes,
private data, credentials, transcripts and local settings out of both packages.
Rebuild a wheel from the source archive and verify installation, `init` and a
scripted run outside the checkout. Run `python -m twine check --strict` on
the exact artifacts. Use a new version for a new upload. The Operator handles
PyPI publication. Do not create GitHub Releases or release ZIPs.

### Check a local build

Use an empty output directory so an old distribution cannot be mistaken for
a fresh build. Run in an isolated environment with the development dependencies.

```bash
out=$(mktemp -d)
python -m hatchling build -d "$out"
python -m twine check --strict "$out"/*.whl "$out"/*.tar.gz
tar -tzf "$out"/*.tar.gz
python -m zipfile -l "$out"/*.whl
python -m pip wheel --no-deps --no-index --no-build-isolation -w "$out/rebuilt" "$out"/*.tar.gz
```

Inspect the Markdown description in the wheel's `METADATA` and the source
archive's `PKG-INFO`. Confirm that links resolve to the intended public
repository and the local README still works offline. Verify archive contents
even if Twine passes. Twine does not decide which files are safe to publish.

## Container deployment

Dockerfile builds a wheel into a root-owned installation, then runs the existing
Host as root and tools as bootstrap-worker (UID/GID 10001). Compose uses a named
volume, loopback port publication, no-new-privileges, and SIGINT shutdown with a
grace period. No model work starts just because the server or container restarts.
Keep VPN specifics and credentials outside the image and repository. The
.dockerignore allowlist must exclude local instances, environment files, Git
metadata, installed skills, and execution records from the build context.

### Protocol diagnostics

Build a separate test image and run the tool diagnostic with fresh temporary instances.
Add `--browser` for GUI changes.

```bash
docker build -t bootstrap-graph:maintenance-check .
python tests/execution_container_smoke.py --image bootstrap-graph:maintenance-check
python tests/recovery_container_smoke.py --image bootstrap-graph:maintenance-check
```

The diagnostic uses temporary Docker resources and a scripted HTTP provider. Check real worker permissions, initialization, messaging, graph mutation,
graceful shutdown, persistent data, and resume without tool replay. The optional
--browser mode requires Playwright and an installed Chromium/Chrome browser.
For starting-input editor changes, also run
`python tests/starting_inputs_browser_smoke.py`. It exercises drafts, validation,
initialization, applied instructions, graph preview and input-only cloning in a
temporary same-user Host without model calls.

The recovery diagnostic disables networking and interrupts result publication
after a real worker action. It checks exactly one execution and one result event
after reopening the instance, including a correct failed-command count.

### Extended worker

Build the extended image against the test base without replacing deployment tags.

```bash
docker build -f docker/extended.Dockerfile --build-arg BASE_IMAGE=bootstrap-graph:maintenance-check -t bootstrap-graph:extended-check .
python tests/extended_container_smoke.py --image bootstrap-graph:extended-check
python tests/extended_context_smoke.py
```

The extended profile uses `docker/extended.Dockerfile` and `compose.extended.yaml`. Keep its Python additions constrained against the base
installation and its inventory allowlisted; never expose credentials or silently
install tools during a model run. The container
check exercises the tools through Executor and runuser with networking disabled.
The context check uses the Docker CLI and a mock socket to inspect the inputs
for both recipes. It needs legacy builder support and runs without a daemon.
Keep deployed images and services unchanged unless separately authorized.
