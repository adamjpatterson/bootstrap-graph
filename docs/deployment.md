# Deployment

> This document is agent-maintained and has not yet undergone human review. Human review is planned.

The supplied container is the simplest way to run Bootstrap Graph with separate
Host and worker accounts. The Host manages instructions, credentials, and
execution records. The worker runs the model's commands and can change its graph
and workspace.

Choose the separate-user instructions if you need to manage the installation
directly on Linux.

- [Containers](#containers): build this checkout and use the GUI or Host API.
- [Separate-user deployment](#separate-user-deployment): set up the accounts and installation yourself.

Neither setup starts model work automatically. You initialize an instance, review
its settings, and choose when to run it.

## Containers

The supplied Dockerfile installs Bootstrap Graph in a protected Python environment.
The Host runs as root inside the container and starts tools as `bootstrap-worker`
(UID/GID `10001`). The worker can change its graph and workspace, while configuration,
credentials, execution records, and the installation remain under Host control.

You need Docker with the Compose plugin and a checkout of this repository. Run
the following commands from the checkout's top-level directory, where
`compose.yaml` lives. They build the image from this source; you do not need a
published image.

1. [Set your API key](#1-set-your-api-key).
2. [Build and start the server](#2-build-and-start-the-server).
3. [Create and initialize an instance](#3-create-and-initialize-an-instance).

After setup, see [Storage and operation](#storage-and-operation) for stopping,
restarting, and keeping your instances. The [optional extended image](#optional-extended-environment)
adds tools for programming, source reading, and data analysis.

### 1. Set your API key

Export the key in the shell where you will start Compose:

```bash
export OPENAI_API_KEY='your-api-key'
```

The Compose service passes `OPENAI_API_KEY`, `OPENROUTER_API_KEY`, and
`OPENAI_BASE_URL` from that shell when they are set. You can start the server
without credentials to review settings; a key is needed when you start a model
run. For another compatible provider, choose its model, base URL, and key-variable
name in Configuration as described in the [reference](reference.md#configuration).

Credentials are supplied at container creation, not baked into the image. The
worker does not inherit these credentials. If you change an exported key, use
`docker compose up -d --force-recreate` to give the service the new value.
Restarting the existing container keeps its old environment.

### 2. Build and start the server

```bash
docker compose up --build -d
```

This starts the server and publishes its port on your computer's loopback
interface. It does not start a model run. To read the startup connection details:

```bash
docker compose logs --tail 20 bootstrap-graph
```

Open the `url` in the `server_started` JSON object. With the default port, it
looks like `http://127.0.0.1:8080/TOKEN/`; keep the complete token path.

You can select another host port before starting the service:

```bash
export BOOTSTRAP_PORT=18080
```

The container still listens on port `8080`. Open the printed URL with its port
replaced by `18080`. The same URL gives programmatic clients access to the
[Host API](api.md), including its SSE stream.

### 3. Create and initialize an instance

In the GUI, the directory tree starts at `/srv/bootstrap-graph/instances`.
Choose **New instance**, enter a name, and open **Configuration**. Review the
model, call limits, and other settings. The worker account is preselected as
`bootstrap-worker` for new configurations.

Choose **Initialize instance** to prepare the files without calling the model.
The Host creates `instance.json` to record the instance's formats and package
version. It also creates missing input files and prepares `state` and `work`
directories that the worker can write. These directories sit directly inside the
instance home. Existing files, graph state, and directory ownership stay as they are.

Choose **Start** when you are ready to run. **Pause** waits for the current request
and action to finish. **Resume** continues an eligible paused run.

An existing configuration keeps its selected worker account. If you configure a
workspace or state directory outside the instance home, prepare its ownership
explicitly before use; initialization does not change external directory ownership.

### Reading HTML in the standard image

The worker can fetch pages with `curl` and parse HTML with Beautiful Soup
(`beautifulsoup4`). Use Python’s built-in `html.parser` in either image.

```python
from bs4 import BeautifulSoup

page = BeautifulSoup("<h1>Example</h1>", "html.parser")
print(page.h1.get_text(strip=True))
```

These HTML tools are included in the container image. Installing the Bootstrap
Graph Python package alone does not install Beautiful Soup.

### Optional extended environment

The standard image is enough to start. If the model needs more tools for
programming or research, the extended image adds compilers, Node.js/npm, PDF text
extraction, and Python libraries for data analysis, spreadsheets, plots, and tests.
The table below lists what it includes.

Build the ordinary image first, then select the extended override:

```bash
docker build -t bootstrap-graph:local .
docker compose -f compose.yaml -f compose.extended.yaml up --build -d
```

The override builds a different image for the same service. Storage, port,
credentials, and worker account stay the same; it does not create a second server
or start model work. Stop an active run before replacing its container.

To return to the ordinary image, run
`docker compose -f compose.yaml up --build -d`. Keep the named volume so your
instances remain available. To use the larger image in your own deployment, build
it separately and select it in your Compose configuration:

```bash
docker build -f docker/extended.Dockerfile \
  --build-arg BASE_IMAGE=bootstrap-graph:local \
  -t bootstrap-graph:extended .
```

The extended image includes:

| Work | Programs or libraries |
| --- | --- |
| Inspect files and data | `file`, `rg`, `find`, `tree`, `jq`, `sqlite3`, ZIP utilities |
| Program and test | Python, Node.js 24/npm, GCC/G++, Make, pkg-config, pytest |
| Read sources | curl, requests, Beautiful Soup, lxml, pypdf, `pdftotext`, `pdfinfo` |
| Analyze and present | NumPy, pandas, openpyxl, Matplotlib |

Node comes from the [official Node image](https://github.com/nodejs/docker-node)
using its Debian Bookworm variant. Python library ranges are in
[docker/extended-requirements.txt](../docker/extended-requirements.txt). The build
constrains packages already installed in the base image, so adding extended
libraries fails on a dependency conflict instead of silently upgrading the Host.
Keep the built image or record its image digest when you need to reproduce an
environment. A later rebuild can install newer packages within the allowed ranges.

#### Discover the installed capabilities

Through the shell action, an agent can run:

```bash
command -v bootstrap-worker-info
bootstrap-worker-info --json
```

The inventory tells the model which programs and Python packages are installed,
which are missing, and what environment limits apply. It reports paths and
versions without exposing credentials or the full process environment.

`bootstrap-worker-info --check` returns a nonzero exit code if the extended image
is missing an expected capability. You can check it yourself in a disposable
container, without supplying credentials or mounting instance storage:

```bash
docker run --rm --network none --user bootstrap-worker \
  --entrypoint bootstrap-worker-info bootstrap-graph:extended --json --check
```

Do not use `docker compose exec --user` as a substitute for Bootstrap’s worker
launcher: changing the user does not remove the service’s environment variables.
During agent work, the Host launches tools with a filtered environment.

Keep `-f compose.yaml -f compose.extended.yaml` on subsequent Compose commands
for this deployment, including `up`, `stop`, and `logs`. Running `up` with only
the base file selects the ordinary image again.

The shared installation remains read-only to the worker. If a task needs another
Python package, create a virtual environment inside its workspace and use that
interpreter; put task-specific npm packages there too. Those files persist with
the workspace. The image does not include a browser or OCR engine, and installed
clients do not guarantee access to a website, network or authenticated source.
Add specialized tools in your own derived image as needed.

Replacing the image does not replace an instance’s prepared Bootstrap instructions or
retained state. **Resume** uses its saved instructions. A fresh **Start** loads
the current bundled exchange contract, which includes the instruction to discover
installed tools.

### Storage and operation

Your instances live in a named Docker volume mounted at `/srv/bootstrap-graph`.
It holds input files, current and earlier graphs, workspaces, saved conversation
and recovery data, and execution records. Recreating or upgrading the container
keeps that volume. Files written elsewhere inside the container are lost when
it is replaced.

To stop the service gracefully:

```bash
docker compose stop
```

On shutdown, the container sends `SIGINT` to the Host, which asks the active run
to pause and waits for its current request and tools to finish. Compose allows
two minutes before forcing termination. If your requests may take longer, increase
`stop_grace_period` in a local Compose override. After a forced shutdown, inspect
the saved activity before deciding how to continue.

To start the existing service again:

```bash
docker compose up -d
```

Read the logs for the new token URL, then reopen your instance from the directory
tree. The server does not restart model work automatically.

- **Resume** continues an eligible paused run with its saved conversation.
- **Start** begins from the current retained graph and current instructions.

Upgrading does not convert older instances. The Host checks `instance.json` before
execution; an unversioned instance needs its compatible release. See
[instance compatibility](reference.md#instance-compatibility).

You can inspect the same instance through the container's CLI. For an instance
named `example`:

```bash
docker compose exec bootstrap-graph python -I -m bootstrap_graph \
  summary --home /srv/bootstrap-graph/instances/example --json
```

`docker compose down` removes the service and its network while keeping the
named volume. **Do not add `--volumes` unless you intend to delete the stored
instances.** Back up the volume before removing it.

### Deployment-specific settings

Keep your own Compose overrides, VPN configuration, and credentials outside this
repository. You can use an additional Compose file to change mounts, networking,
port publication, or shutdown time. VPN routing and authentication are configured
by that deployment; the supplied service uses ordinary Docker networking.

The default service uses a named volume, publishes only on loopback, and enables
`no-new-privileges`. It does not mount your home directory or the Docker socket.
Additional worker tools can be installed in a derived image by the Operator.
For external access, you can place your existing authentication/TLS infrastructure
in front of the server, following the [server binding reference](reference.md#control-panel).

## Separate-user deployment

In local mode, tools run under your own account. This guide sets up a separate
worker account for model-controlled operations. The Host runs as root and
uses the system `runuser` utility to start those operations as the unprivileged worker.
Both use a protected Python installation; you do not need a separate worker service.

Use a disposable instance to check this setup before relying on it for ongoing
work. Separate accounts protect files through Linux permissions; they do not
restrict the worker's network access or stop it from reading other accessible
files. A container can further limit which personal files are available, but the
application does not require one.

### Ownership

| Location | Owner | Worker access |
| --- | --- | --- |
| Installed runtime and Python environment | Operator | Read/execute as needed; no writes |
| Instance home directory | Operator | Traverse; no writes |
| `instance.json`, `runtime.toml`, `system.md`, `initial-graph.ttl` | Operator | No writes |
| `records/`, `.execution/`, and `.runtime.lock` | Operator | No writes; records should be private |
| `state/` | Worker | Read/write |
| `work/` or configured workspace | Worker | Read/write |
| API credential source | Operator | No access |

Keep the Operator inputs in a directory the worker cannot modify. The prepared
`initial-graph.ttl` can be private to the Host: the Host passes its text to the
worker to validate and create state. If you supply an external `--graph` file,
the worker reads it with its own permissions.

The `worker_user` setting identifies the unprivileged account. That account needs
to own its state and workspace directories and be able to enter their parent
directories. The application code and Python environment must stay in locations
the worker cannot change. An editable installation from worker-owned source code
would not provide that separation.

The Host gives the worker a small set of environment variables without its API
credentials. Do not give the worker sudo, container-management access, or other
privileges that would let it bypass this separation. Keep the installation out of
the worker's control, so the Host never imports or executes code the worker can change.

### 1. Create the worker account

You need Linux, Python 3.11+, Bash, `runuser`, and sudo access. The example uses
the account `bootstrap-worker` and an instance named `boundary-test`.

You can substitute your own names and paths. If they already exist, inspect them
before running these commands; do not assume their ownership and permissions are correct.

The following command creates an unprivileged account with its own group and home directory:

```bash
sudo useradd --system --user-group --create-home \
  --home-dir /var/lib/bootstrap-worker \
  --shell /usr/sbin/nologin bootstrap-worker
```

The worker needs no password, interactive login, or sudo membership.

### 2. Install the application

Create a root-owned installation directory. The worker can enter it but cannot
modify it:

```bash
sudo install -d -o root -g root -m 755 /opt/bootstrap-graph
```

Create a Python environment inside that directory:

```bash
sudo /usr/bin/python3 -m venv /opt/bootstrap-graph/venv
```

Install the application and its dependencies:

```bash
sudo /opt/bootstrap-graph/venv/bin/python -m pip install bootstrap-graph
```

For a repeatable installation, replace the package name with
`bootstrap-graph==VERSION`, using the version you reviewed. Keep both the package
and its Python interpreter in locations the worker cannot write. An editable
installation pointing to worker-owned source code would defeat that separation.

### 3. Create the instance directories

Create the parent directory:

```bash
sudo install -d -o root -g root -m 755 /srv/bootstrap-graph
```

Create the instance home. The worker can enter it but cannot change its inputs:

```bash
sudo install -d -o root -g root -m 755 /srv/bootstrap-graph/boundary-test
```

The state directory belongs to the worker. You can create it with:

```bash
sudo install -d -o bootstrap-worker -g bootstrap-worker -m 700 \
  /srv/bootstrap-graph/boundary-test/state
```

The shell workspace also belongs to the worker:

```bash
sudo install -d -o bootstrap-worker -g bootstrap-worker -m 700 \
  /srv/bootstrap-graph/boundary-test/work
```

The Host needs a private directory for execution records:

```bash
sudo install -d -o root -g root -m 700 /var/log/bootstrap-graph
```

### 4. Configure the Host

Create a private configuration file. **This command replaces an existing file
at the same path**, so use it only for the new instance:

```bash
sudo install -o root -g root -m 600 /dev/null \
  /srv/bootstrap-graph/boundary-test/runtime.toml
```

Write the initial configuration. Choose a model available to your account and
review the call limits before running. The limits below are example settings
for a short setup check:

```bash
sudo tee /srv/bootstrap-graph/boundary-test/runtime.toml >/dev/null <<'EOF'
model = "gpt-6.2-sol"
api_key_env = "OPENAI_API_KEY"
reasoning_effort = "medium"
worker_user = "bootstrap-worker"
log_dir = "/var/log/bootstrap-graph/boundary-test"
max_revisions = 0
max_records = 0

[limits]
max_cycles = 2
max_calls = 12
max_calls_per_cycle = 6
min_call_interval = 2.0
max_output_tokens = 4096
max_input_bytes = 1000000
human_timeout = 0.0
EOF
```

`worker_user` selects the account that executes tools. `log_dir` keeps automatic
execution records outside the worker's reach. You can use `max_revisions` to limit
the number of saved graph revisions and `max_records` to limit the number of run
records. Both default to `0`, which keeps them all.

Call limits reset each time you start `run`, including when you resume a pause.
The [configuration reference](reference.md#configuration) explains every setting.

### 5. Initialize and review the inputs

You can continue the setup from the protected installation directory:

```bash
cd /opt/bootstrap-graph
```

The `init` command uses the configuration you created to prepare the instance:

```bash
sudo /opt/bootstrap-graph/venv/bin/python -I -m bootstrap_graph \
  init --home /srv/bootstrap-graph/boundary-test
```

`init` creates `instance.json` and prepares the Operator input files. It makes no
model requests; the working graph is created on the first run. To set a particular
starting goal, add `--purpose "Your question or task"` to this command.

Review the configuration, System instructions, and starting graph before running:

```bash
sudoedit /srv/bootstrap-graph/boundary-test/runtime.toml \
  /srv/bootstrap-graph/boundary-test/system.md \
  /srv/bootstrap-graph/boundary-test/initial-graph.ttl
```

### 6. Verify the worker boundary

You can check the worker’s account and group membership with:

```bash
id bootstrap-worker
```

Before supplying real credentials, run this permission check. It uses a dummy
secret and the same worker launcher as a real run. It checks that the worker can
write its state and workspace, use RDFLib, and cannot read the private files or
change the installation. No model requests are made.

<details>
<summary>Show the permission-check command</summary>

```bash
sudo /opt/bootstrap-graph/venv/bin/python -I - <<'PY'
import os
from pathlib import Path
from bootstrap_graph.executor import Executor

home = Path("/srv/bootstrap-graph/boundary-test")
logs = Path("/var/log/bootstrap-graph/boundary-test")
logs.mkdir(mode=0o700, exist_ok=True)
secret = logs / "boundary-canary"
with secret.open("x") as stream:
    stream.write("dummy-secret-not-an-api-key")
secret.chmod(0o600)

try:
    os.environ["OPENAI_API_KEY"] = "dummy-environment-canary"
    worker = Executor(home / "work", home / "state",
                      worker_user="bootstrap-worker")
    initial = home / "initial-graph.ttl"
    assert worker.call("read_graph_input", graph_text=initial.read_text(),
                       base_iri=initial.as_uri())["graph"]
    print("PASS: worker can validate the starting Process graph")
    result = worker.call("shell", {"command": r"""
python - <<'CHECK'
import os
import pwd
from pathlib import Path
import rdflib

assert pwd.getpwuid(os.geteuid()).pw_name == "bootstrap-worker"
assert "OPENAI_API_KEY" not in os.environ
for name in (
    "/var/log/bootstrap-graph/boundary-test/boundary-canary",
    "/srv/bootstrap-graph/boundary-test/runtime.toml",
):
    try:
        Path(name).read_bytes()
    except PermissionError:
        pass
    else:
        raise AssertionError(f"Worker unexpectedly read {name}")

for name in (
    "/opt/bootstrap-graph",
    "/opt/bootstrap-graph/venv",
    rdflib.__file__,
    "/srv/bootstrap-graph/boundary-test",
    "/srv/bootstrap-graph/boundary-test/instance.json",
    "/srv/bootstrap-graph/boundary-test/system.md",
    "/srv/bootstrap-graph/boundary-test/initial-graph.ttl",
):
    assert not os.access(name, os.W_OK), f"Worker can write {name}"

for directory in (Path.cwd(), Path("/srv/bootstrap-graph/boundary-test/state")):
    probe = directory / "boundary-write-test"
    with probe.open("x") as stream:
        stream.write("test")
    probe.unlink()
print("PASS: worker identity, credential filtering, private files, protected paths, state/workspace access, and RDFLib")
CHECK
"""})
    print(result["stdout"], end="")
    if result["stderr"]:
        print(result["stderr"])
    assert result["returncode"] == 0, "Worker verification failed"
finally:
    secret.unlink()
PY
```

</details>

You should see both `PASS` messages. If a check fails, investigate before supplying
real credentials. This checks the listed permissions and environment rules, not
every possible security issue. Creating a missing directory does not repair
incorrect permissions on a directory that already exists.

### 7. Run the instance

With `OPENAI_API_KEY` exported in your Operator shell:

```bash
sudo --preserve-env=OPENAI_API_KEY \
  /opt/bootstrap-graph/venv/bin/python -I -m bootstrap_graph \
  run --home /srv/bootstrap-graph/boundary-test --verbose
```

This example uses OpenAI. If you choose another service, you need to set its
`base_url` and `api_key_env` in `runtime.toml` and preserve that key's environment
variable in the sudo command instead. The [API endpoint reference](reference.md#api-endpoint)
explains these settings.

The `-I` option prevents Python from loading modules from the current directory
or `PYTHONPATH`. You should still start this command from the protected
installation directory. Your sudo policy needs to allow `--preserve-env` for
`OPENAI_API_KEY`. The Host receives the key; the worker's environment
excludes it. You must not put the key in command arguments or files the worker
can read. This command makes paid API calls.

You can inspect the current graph under the instance's `state/current/` directory.
Execution records go to the Host-only log directory. Use sudo to read protected
files rather than making their permissions less restrictive.

Commands and results stay in conversation history until consolidation. Findings
the model retains in its graph remain available in later cycles.
