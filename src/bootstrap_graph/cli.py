"""Command-line entry point for instance homes and model execution."""
import argparse
import fcntl
import json
import math
import os
import pwd
import sys
import tempfile
import tomllib
from pathlib import Path
from contextlib import contextmanager

from .endpoints import resolve_base_url
from .executor import Executor
from .archives import archive_name, prune_records, validate_count
from .defaults import template_path, runtime_text
from .progress import JSONProgress, Progress
from .retries import RetryPolicy
from .runtime import Journal, Limits, OpenAIModel
from .sampling import sampling_parameters
from .instance import read_manifest, initialize_manifest, record_run, has_inputs


def absolute(path):
    return Path(path).expanduser().absolute()


class CollectOption(argparse.Action):
    """Accumulate repeated filters across the root parser and a subcommand."""

    def __call__(self, parser, namespace, value, option_string=None):
        values = parser.repeated_options[self.dest]
        values.append(value)
        setattr(namespace, self.dest, values.copy())


class CLIParser(argparse.ArgumentParser):
    """Keep options usable before or after commands, with focused command help."""

    def parse_args(self, args=None, namespace=None):
        arguments = list(sys.argv[1:] if args is None else args)
        # Subparser errors use the same output contract as the root parser.
        self.json_errors = "--json" in arguments
        self.repeated_options = {"event": [], "tool": []}
        for child in getattr(self, "command_parsers", {}).values():
            child.json_errors = self.json_errors
            child.repeated_options = self.repeated_options
        parsed = super().parse_args(arguments, namespace)
        return parsed

    def error(self, message):
        if getattr(self, "json_errors", False):
            report_error(ValueError(message), True)
            self.exit(2)
        super().error(message)


def report_error(error, as_json=False):
    if as_json:
        JSONProgress()({"status": "error", "error": {"type": type(error).__name__, "message": str(error)}})
    else:
        print(f"bootstrap-graph: {error}", file=sys.stderr)


def records_directory(home, config_path, config, override=None):
    """Use the same records location for execution and read-only inspection."""
    if override is not None:
        return absolute(override)
    configured = config.get("log_dir")
    if configured is None:
        return home / "records"
    if not isinstance(configured, str) or not configured.strip():
        raise ValueError("log_dir must be nonempty text")
    return absolute(config_path.parent / configured)


def inspect_records(args):
    from .records import list_records, select_record, events, summarize
    if args.limit < 0 or (args.cycle is not None and args.cycle < 1):
        raise ValueError("--limit must be nonnegative and --cycle must be positive")
    if any((args.resume, args.workspace, args.graph, args.purpose,
            args.system, args.state_dir, args.local, args.verbose, args.worker_user)):
        raise ValueError("Record inspection does not accept execution or initialization options")
    if args.command == "runs" and (args.record or args.cycle is not None or args.event or args.tool or args.failure):
        raise ValueError("runs accepts --limit but no event or record selection")
    if args.command == "summary" and (args.cycle is not None or args.event or args.tool or args.limit or args.failure):
        raise ValueError("summary accepts --record but no event filters")
    home = absolute(args.home)
    config_path = absolute(args.config) if args.config else home / "runtime.toml"
    if args.log_dir is not None:
        directory = absolute(args.log_dir)
    else:
        if args.config and not config_path.is_file():
            raise ValueError(f"Configuration does not exist: {config_path}")
        config = tomllib.loads(config_path.read_text(encoding="utf-8")) if config_path.exists() else {}
        directory = records_directory(home, config_path, config)
    records = list_records(directory, home)
    output = JSONProgress()
    if args.command == "runs":
        output(records[:args.limit] if args.limit else records)
    else:
        record = select_record(records, args.record)
        if args.command == "summary":
            output(summarize(record))
        else:
            for event in events(record["path"], cycle=args.cycle, kinds=args.event,
                                tools=args.tool, limit=args.limit, failure=args.failure):
                output(event)
                if not output.enabled:
                    break
    return 0


COMMAND_OPTIONS = {
    "inputs": {"action", "input_file", "digest", "target", "purpose", "local", "input_revision"},
    "init": {"worker_user", "local", "workspace", "state_dir", "purpose", "graph", "system"},
    "inspect": {"local", "workspace", "state_dir"},
    "run": {"local", "workspace", "state_dir", "resume", "system", "log_dir", "verbose"},
    "adopt-system": {"local", "workspace", "state_dir", "system"},
    "runs": {"log_dir", "limit"},
    "summary": {"log_dir", "record"},
    "events": {"log_dir", "record", "cycle", "event", "tool", "limit", "failure"},
}


def add_options(result, allowed=None):
    def add(*flags, group=None, **kwargs):
        destination = flags[0].removeprefix("--").replace("-", "_")
        # Keep options usable before or after the command, while showing
        # only relevant options in each command's help.
        if allowed is not None and destination not in allowed:
            kwargs["help"] = argparse.SUPPRESS
        (group if group is not None else result).add_argument(
            *flags, default=argparse.SUPPRESS, **kwargs)

    add("--action", choices=['show','save','preview','validate','reset','discard','apply','initialize','clone'], help="Starting-input operation (default: show)")
    add("--input-file", type=Path, help="JSON input bundle; - reads standard input")
    add("--digest", help="Starting-input digest from inspection; required for mutations")
    add("--input-revision", help="Read a saved instruction revision digest (inputs show only)")
    add("--target", type=Path, help="New, nonexistent instance directory for clone")
    add("--record", help="Saved invocation name or path (default: most recent)")
    add("--cycle", type=int, help="Select events from this cycle")
    add("--event", action=CollectOption, help="Select an event type; repeat to include more")
    add("--tool", action=CollectOption, help="Select a tool and its results; repeat to include more")
    from .failures import KINDS
    add("--failure", choices=KINDS, help="Select recorded rejected responses, command failures or API failures")
    add("--limit", type=int, help="Maximum records or matching events (0: all)")
    add("--serve", action="store_true", help="Start the control panel server")
    add("--port", type=int, help="Control panel port (default: choose an available port)")
    add("--bind", help="Control panel listening IP address (default: 127.0.0.1)")
    add("--browse-root", type=Path, help="Initial GUI directory-tree root (default: remembered root or launch directory)")
    add("--open", action="store_true", help="Open the control panel in a browser")
    add("--home", type=Path, help="Instance home (CLI default: .bootstrap; GUI default: none)")
    add("--config", type=Path, help="Override the instance runtime.toml")
    add("--resume", type=Path, help="Resume a paused invocation from its records directory")
    add("--workspace", type=Path, help="Shell workspace (default: <home>/work)")
    add("--graph", type=Path, help="Initial graph file; defaults to local or bundled process.ttl")
    add("--purpose", help="Initial purpose (init), or a Purpose edit for inputs --action preview")
    add("--system", metavar="PATH", type=Path, help="Operator Bootstrap instructions (.md)")
    add("--state-dir", type=Path, help="Override <home>/state")
    add("--log-dir", type=Path, help="Override <home>/records")
    add("--verbose", action="store_true", help="Print live cycle, API, and tool progress; --json selects JSON Lines on stdout")
    add("--json", action="store_true", help="Machine-readable output and errors; run --verbose streams complete JSON events")
    add("--worker-user", help="Default worker account for new configuration (init or --serve)")
    add("--local", action="store_true", help="Same-user controlled tests; refuses root")


def parser():
    result = CLIParser(prog="bootstrap-graph", description="Bootstrap fresh model contexts from a mutable graph")
    add_options(result)
    commands = result.add_subparsers(dest="command", title="commands")
    result.command_parsers = {}
    for name, options in COMMAND_OPTIONS.items():
        child = commands.add_parser(name, description={
            "inputs": "Inspect, save, validate and initialize starting inputs; JSON input fields: system, contract, graph, base_iri.",
            "init": "Prepare instance inputs for review without starting the model.",
            "inspect": "Read the current Process graph and its revision metadata.",
            "run": "Run from the saved graph, or resume a paused conversation.",
            "adopt-system": "Replace prepared System instructions for future runs.",
            "runs": "List this instance's invocation records without starting a worker or model.",
            "summary": "Recompute one invocation's outcomes and counts from its saved journal.",
            "events": "Read complete journal events, optionally filtered by cycle, type, or tool.",
        }[name])
        add_options(child, options | {"home", "config", "json"})
        result.command_parsers[name] = child
    # Root defaults survive subparser parsing; options work before or after a command.
    result.set_defaults(**{name: None for name in (
        "home", "config", "record", "cycle", "failure", "port", "bind", "browse_root", "resume",
        "workspace", "graph", "purpose", "system", "state_dir", "log_dir", "worker_user", "action", "input_file", "digest", "target", "input_revision")})
    result.set_defaults(serve=False, open=False, verbose=False, json=False, local=False,
                        event=[], tool=[], limit=0)
    return result


def prepared_system(home):
    """Locate Markdown instructions without adopting an unsupported older input."""
    home = Path(home)
    unsupported = home / "system.ttl"
    if unsupported.exists() or unsupported.is_symlink():
        raise ValueError("Unsupported System instructions: this release requires system.md. No conversion was made.")
    path = home / "system.md"
    return path if path.exists() or path.is_symlink() else None


def instruction_text(home, system_source=None, *, prepare=True, replace=False):
    """Read Markdown and optionally install it as the instance's System input."""
    home = Path(home)
    saved = prepared_system(home)
    if not prepare and system_source is None:
        from .inputs import selected
        bundle = selected(home)
        if bundle is not None:
            return bundle['inputs']['system']
        from .instance import INPUT_FORMAT
        if (home/'instance.json').exists() and read_manifest(home)['instance_format'] == INPUT_FORMAT:
            raise ValueError('Missing selected instruction revision; restore the Operator input metadata from backup')
    if not prepare and saved is None:
        raise ValueError("Missing prepared system instructions; run init first")
    if system_source is not None:
        path = absolute(system_source)
    elif replace or saved is None:
        path = template_path("system.md")
    else:
        path = saved
    if path.suffix != ".md":
        raise ValueError("System instructions require a Markdown (.md) file")
    text = path.read_text(encoding="utf-8")
    if not text.strip():
        raise ValueError("System instructions must not be empty")
    if prepare and (replace or saved is None):
        atomic_write(home / "system.md", text.encode("utf-8"))
    return text


def graph_input_arguments(executor, source):
    """Align bundled graph references with shell paths; preserve imported bases."""
    path = absolute(source)
    arguments = {"graph_path": str(path)}
    if path == Path(__file__).with_name("templates") / "process.ttl":
        base = executor.workspace.as_uri()
        arguments["base_iri"] = base if base.endswith("/") else base + "/"
    return arguments


def initialize_state(home, executor, source=None, prepared=False):
    """Expose the starting graph without privileged reads of external graph files."""
    seed = home / "initial-graph.ttl"
    state = executor.call("read_state_optional")
    if state is None:
        if source is not None:
            state = executor.call("initialize", graph_path=str(absolute(source)))
        elif seed.exists() or seed.is_symlink():
            # Revision-aware instances use the approved immutable snapshot.
            # Prepared-file instances retain their established file-based workflow.
            from .inputs import selected
            bundle = selected(home)
            graph_text = bundle['inputs']['graph'] if bundle else seed.read_text(encoding="utf-8")
            base_iri = bundle['inputs']['base_iri'] if bundle else seed.absolute().as_uri()
            state = executor.call("initialize", graph_text=graph_text, base_iri=base_iri)
        else:
            if prepared:
                raise ValueError("Missing prepared initial-graph.ttl; run init first")
            state = executor.call("initialize", **graph_input_arguments(executor, template_path("process.ttl")))
    if not prepared and state.get("parent") is None and not (seed.exists() or seed.is_symlink()):
        # Copy validated worker-returned text, not the external source with Host privileges.
        # This also recovers a failed input-copy write after the initial state committed.
        atomic_write(seed, state["graph"].encode("utf-8"))
    return state


def prepare_purpose(home, executor, source, purpose):
    """Create a purpose-specific seed without replacing existing inputs or state."""
    seed = home / "initial-graph.ttl"
    if seed.exists() or seed.is_symlink():
        raise ValueError("--purpose requires a new starting graph; initial-graph.ttl already exists")
    source = absolute(source)
    initial = executor.call("read_graph_input", **graph_input_arguments(executor, source), purpose=purpose)
    atomic_write(seed, initial["graph"].encode("utf-8"))


def prepare_worker_directories(home, executor):
    """Provision missing direct children without opening worker-owned contents."""
    if os.geteuid() != 0 or not executor.worker_user:
        return
    account = pwd.getpwnam(executor.worker_user)
    descriptor = os.open(home, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        info = os.fstat(descriptor)
        if info.st_uid != 0 or info.st_mode & 0o022:
            raise ValueError("Separate-user initialization requires a root-owned home without group or other write access")
        for path in (executor.state_dir, executor.workspace):
            if path.parent != home:
                continue  # Custom external paths remain explicitly Operator-provisioned.
            try:
                os.mkdir(path.name, mode=0o700, dir_fd=descriptor)
            except FileExistsError:
                continue  # Never change existing ownership or follow a worker-owned link.
            child = os.open(path.name, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=descriptor)
            try:
                os.fchown(child, account.pw_uid, account.pw_gid)
            finally:
                os.close(child)
    finally:
        os.close(descriptor)


def prepare_inputs(home, executor, *, purpose=None, graph=None, system_source=None):
    """Prepare missing inputs under the caller's instance lock, without active state."""
    from .inputs import directory, inspect as inspect_inputs, initialize as initialize_inputs
    if (directory(home)/'draft.json').exists() or (directory(home)/'initializing.json').exists():
        if any((purpose, graph, system_source)):
            raise ValueError('Saved starting-input draft exists; edit it through inputs before initialization')
        current = inspect_inputs(home, executor.workspace)
        initialize_inputs(home, executor, current['digest'])
        return home/'initial-graph.ttl'
    initialize_manifest(home)
    if graph is None:
        graph = template_path('process.ttl')
    prepare_worker_directories(home, executor)
    if purpose is not None:
        if not isinstance(purpose, str) or not purpose.strip():
            raise ValueError("Purpose must not be empty")
    instruction_text(home, system_source=system_source)
    if purpose is not None:
        prepare_purpose(home, executor, graph, purpose)
    seed = home / "initial-graph.ttl"
    if not (seed.exists() or seed.is_symlink()):
        source = absolute(graph)
        initial = executor.call("read_graph_input", **graph_input_arguments(executor, source))
        atomic_write(seed, initial["graph"].encode("utf-8"))
    return seed


def atomic_write(target, data):
    descriptor, temporary = tempfile.mkstemp(prefix=".pending-", dir=target.parent)
    try:
        with os.fdopen(descriptor, "wb") as stream:
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, target)
        directory = os.open(target.parent, os.O_RDONLY | os.O_DIRECTORY)
        try:
            os.fsync(directory)
        finally:
            os.close(directory)
    finally:
        Path(temporary).unlink(missing_ok=True)


@contextmanager
def instance_lock(home):
    with (home / ".runtime.lock").open("a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError as error:
            raise ValueError("Another Host owns this instance home") from error
        yield


def validate_configuration(config):
    """Validate settings shared by the CLI and control panel without starting work."""
    allowed = {"model", "api_key_env", "reasoning_effort", "temperature", "top_p", "worker_user", "workspace",
               "log_dir", "tool_timeout", "output_limit", "max_revisions", "max_records", "base_url",
               "limits", "api_retries", "retry_initial_delay", "retry_max_delay",
               "message_layout", "authorship_labels", "consolidation_roles", "external_input_role", "role_mapping_explanation"}
    unknown = config.keys() - allowed
    if unknown:
        raise ValueError("Unknown configuration fields: " + ", ".join(sorted(unknown)))
    from .message_layout import settings
    settings(config)
    sampling_parameters(config)
    for name in ("model", "api_key_env", "reasoning_effort", "worker_user", "workspace", "log_dir"):
        if name in config and (not isinstance(config[name], str) or not config[name].strip()):
            raise ValueError(f"{name} must be nonempty text")
    timeout = config.get("tool_timeout", 60)
    if isinstance(timeout, bool) or not isinstance(timeout, (int, float)) or not math.isfinite(timeout) or timeout <= 0:
        raise ValueError("tool_timeout must be positive and finite")
    output_limit = config.get("output_limit", 32000)
    if type(output_limit) is not int or output_limit <= 0:
        raise ValueError("output_limit must be a positive integer")
    validate_count(config.get("max_revisions", 0), "max_revisions")
    base_url = resolve_base_url(config.get("base_url"))
    max_records = validate_count(config.get("max_records", 0), "max_records")
    limits = Limits(**config.get("limits", {})).validate()
    retry_policy = RetryPolicy(**{name: config[name] for name in RetryPolicy.__dataclass_fields__
                                  if name in config}).validate()
    return base_url, max_records, limits, retry_policy


def main(argv=None, *, interface=None):
    argument_parser = parser()
    args = argument_parser.parse_args(argv)
    if args.failure is not None and args.command not in ("events","summary","runs"):
        argument_parser.error("--failure is only available with events")
    if args.serve:
        if args.command or any((args.config, args.resume, args.workspace, args.graph,
                                args.purpose,
                                args.system, args.state_dir, args.log_dir,
                                args.verbose, args.record, args.cycle, args.event, args.tool, args.limit, args.failure,
                                args.action, args.input_file, args.digest, args.target, args.input_revision)):
            argument_parser.error("--serve accepts only --home, --local, --bind, --port, --browse-root, --open, --worker-user, and --json")
        from .web import serve
        try:
            return serve(args.home, local=args.local or os.geteuid() != 0,
                         port=args.port or 0,
                         bind=args.bind if args.bind is not None else "127.0.0.1",
                         open_browser=args.open, browse_root=args.browse_root,
                         **({"json_output": True} if args.json else {}),
                         **({"worker_user": args.worker_user} if args.worker_user is not None else {}))
        except (ValueError, OSError) as error:
            report_error(error, args.json)
            return 1
    if args.command is None:
        argument_parser.error("choose a command or --serve")
    if args.port is not None or args.open or args.bind is not None or args.browse_root is not None:
        argument_parser.error("--bind, --port, --browse-root, and --open require --serve")
    args.home = args.home or Path(".bootstrap")
    report = interface.report if interface is not None else print
    try:
        if args.command == 'inputs':
            from .inputs import operate
            if any((args.resume, args.graph, args.system, args.workspace, args.state_dir, args.worker_user, args.log_dir, args.verbose, args.record, args.cycle, args.event, args.tool, args.limit)):
                raise ValueError('Use runtime.toml to configure starting-input operations')
            value = None
            if args.input_file:
                raw = sys.stdin.read() if str(args.input_file) == '-' else args.input_file.read_text(encoding='utf-8')
                value = json.loads(raw)
            configuration = args.config.read_text(encoding='utf-8') if args.config else None
            result = operate(args.home, local=args.local, action=args.action or 'show', value=value,
                             expected=args.digest, configuration=configuration, target=args.target, new_purpose=args.purpose, revision=args.input_revision)
            report(json.dumps(result, ensure_ascii=False))
            return 0 if result.get('valid', True) else 1
        if any((args.action, args.input_file, args.digest, args.target, args.input_revision)):
            raise ValueError('--action, --input-file, --digest and --target require inputs')
        if args.command in ("runs", "summary", "events"):
            return inspect_records(args)
        if args.record or args.cycle is not None or args.event or args.tool or args.limit:
            raise ValueError("--record, --cycle, --event, --tool, and --limit are record-inspection options")
        if args.worker_user is not None:
            if args.command != "init":
                raise ValueError("--worker-user is only available with init or --serve; run uses runtime.toml")
            if args.local:
                raise ValueError("Choose --worker-user or --local")
            if not args.worker_user.strip():
                raise ValueError("Worker account must be nonempty text")
        if args.purpose is not None:
            if args.command != "init":
                raise ValueError("--purpose is only available with init")
            if not args.purpose.strip():
                raise ValueError("Purpose must not be empty")
        if args.command == "run" and args.graph is not None:
            raise ValueError("--graph is an init input; run init --graph first")
        if args.resume and args.command != "run":
            raise ValueError("--resume is only available with run")
        if args.system and args.command not in ("init", "run", "adopt-system"):
            raise ValueError("--system is supported by init, run, and adopt-system")
        if args.resume and args.system:
            raise ValueError("Resume uses the saved instructions; omit --system")
        home = absolute(args.home)
        config_path = absolute(args.config) if args.config else home / "runtime.toml"
        if args.command in ("run", "adopt-system") or (args.command == "init" and has_inputs(home)):
            read_manifest(home)
        if args.command == "init" and args.state_dir:
            selected_current = absolute(args.state_dir) / "current"
            if selected_current.exists() or selected_current.is_symlink():
                read_manifest(home)
        if args.command == "init" and not args.config and not config_path.exists() and not config_path.is_symlink():
            home.mkdir(parents=True, exist_ok=True, mode=0o755)
            with instance_lock(home):
                if not config_path.exists() and not config_path.is_symlink():
                    from .inputs import directory, read_json, preview as preview_inputs
                    folder = directory(home)
                    pending_inputs = read_json(folder/'initializing.json') or read_json(folder/'draft.json')
                    if pending_inputs is not None:
                        checked = preview_inputs(pending_inputs)
                        if not checked['valid']:
                            raise ValueError('Invalid starting inputs: '+json.dumps(checked['errors']))
                    template = template_path("runtime.example.toml")
                    draft = runtime_text(args.worker_user, template)
                    validate_configuration(tomllib.loads(draft))
                    initialize_manifest(home)
                    atomic_write(config_path, draft.encode("utf-8"))
        if args.command == "run" and not config_path.is_file():
            raise ValueError(f"Missing prepared configuration: {config_path}; run init first")
        config = tomllib.loads(config_path.read_text(encoding="utf-8")) if config_path.exists() or config_path.is_symlink() else {}
        if args.config and not config_path.exists():
            raise ValueError(f"Configuration does not exist: {config_path}")
        if args.worker_user is not None and config.get("worker_user") != args.worker_user:
            raise ValueError("Existing configuration has a different worker account; edit runtime.toml explicitly")
        if args.command != "inspect":
            base_url, max_records, limits, retry_policy = validate_configuration(config)
        if args.workspace:
            workspace = absolute(args.workspace)
        elif config.get("workspace"):
            workspace = absolute(config_path.parent / config["workspace"])
        else:
            workspace = home / "work"
        state_dir = absolute(args.state_dir) if args.state_dir else home / "state"
        if not args.state_dir and (home / "current").exists() and not (state_dir / "current").exists():
            raise ValueError("Existing state is directly under the home; move it into state/ or select --state-dir explicitly")
        executor = Executor(workspace, state_dir, config.get("worker_user"), args.local,
                            config.get("tool_timeout", 60), config.get("output_limit", 32000),
                            max_revisions=config.get("max_revisions", 0))
        if args.command == "inspect":
            report(json.dumps(executor.call("read_state"), ensure_ascii=False, indent=2))
            return 0
        if args.command == "run":
            if not home.is_dir():
                raise ValueError("Missing instance home; run init first")
            if not args.resume and prepared_system(home) is None:
                raise ValueError("Missing prepared system instructions; run init first")
        else:
            home.mkdir(parents=True, exist_ok=True, mode=0o755)
        if args.command == "init":
            with instance_lock(home):
                seed = prepare_inputs(home, executor, purpose=args.purpose, graph=args.graph,
                                      system_source=args.system)
            report(json.dumps({"home": str(home), "initial_graph": str(seed)}))
            return 0
        if args.command == "adopt-system":
            with instance_lock(home):
                read_manifest(home)
                state = executor.call("read_state")
                from .inputs import inspect as inspect_inputs, publish
                before = inspect_inputs(home, executor.workspace)['installed']
                # Validate the replacement before selecting or writing anything.
                instruction_text(home, args.system or template_path('system.md'), prepare=False)
                publish(home, before)
                instruction_text(home, args.system, replace=True)
                target = prepared_system(home)
                publish(home, {**before, 'system': target.read_text(encoding='utf-8')})
            report(json.dumps({"home": str(home), "revision": state["revision"], "system": str(target)}))
            return 0
        read_manifest(home)
        if not config.get("model"):
            raise ValueError(f"Set model in {home / 'runtime.toml'}, or provide --config")
        key = os.environ.get(config.get("api_key_env", "OPENAI_API_KEY"))
        if not key:
            raise ValueError("The configured API key environment variable is not set")
        log_dir = records_directory(home, config_path, config, args.log_dir)
        log_dir.mkdir(parents=True, exist_ok=True, mode=0o700)
        # Operator-owned home lock is independent of the configurable records directory.
        with instance_lock(home):
            read_manifest(home)
            from .recovery import read_session
            read_session(home)  # Refuse damaged recovery evidence before initializing state or opening a client.
            from .execution import Runtime, load_resume
            from .message_layout import settings, explanation
            presentation_options = settings(config)
            resume = None
            if args.resume:
                resume = load_resume(args.resume, executor, config["model"], args.local, base_url=base_url,
                    **presentation_options)
                instructions = resume["instructions"]
            else:
                instructions = instruction_text(home, system_source=args.system, prepare=False)
                from .inputs import selected, require_ready, execution_revision
                require_ready(home, workspace)
                input_bundle = selected(home)
                contract = input_bundle['inputs']['contract'] if input_bundle else template_path("exchange-contract.md").read_text(encoding="utf-8")
                input_revision = execution_revision(home, workspace, instructions, contract)
                instructions += "\n\n" + contract
                instructions += explanation(presentation_options)
            json_output = JSONProgress(sys.stdout) if args.json else None
            progress = (json_output if args.json else Progress(sys.stderr)) if args.verbose else None
            if interface is not None:
                progress = interface.observe
            journal = Journal(log_dir / archive_name(), observer=progress)
            journal.start(home, resume_source=resume["source"] if resume else None)
            record_run(home)
            executor.invocation_id = journal.directory.name
            journal.event("configuration", model=config["model"], base_url=base_url, local=args.local, home=str(home),
                          invocation_id=journal.directory.name,
                          resume_source=resume["source"] if resume else None,
                          worker_user=config.get("worker_user"), state_dir=str(state_dir),
                          workspace=str(workspace), instructions=instructions, config=config,
                          input_revision=input_revision if resume is None else resume.get('input_revision'))
            if resume is None:
                initialized = initialize_state(home, executor, prepared=True)
                journal.event("state_ready", revision=initialized["revision"], invocation_id=journal.directory.name)
                if initialized.get("retention_warning"):
                    report(initialized["retention_warning"], file=sys.stderr)
                executor.call("prepare_workspace")
            report(f"Records: {journal.directory}", file=sys.stderr, flush=True)
            model = OpenAIModel(config["model"], key, config.get("reasoning_effort"), base_url=base_url,
                                **sampling_parameters(config))

            emit = interface.emit if interface is not None else (
                (lambda text: None) if args.json else (progress.line if progress is not None else print))
            human_options = {}
            if interface is not None:
                human_options.update(human=interface.ask, request=interface.request, send=lambda text: None,
                                     inbox=interface.peek,
                                     should_stop=interface.stopping.is_set,
                                     sleep=interface.stopping.wait)
            if interface is not None:
                human_options['inbox_ack'] = interface.acknowledge
            runtime = None
            try:
                runtime = Runtime(model, executor, instructions, journal, limits, emit=emit, instance_home=home,
                                  **presentation_options,
                                  retry_policy=retry_policy, **human_options)
                result = runtime.run(resume=resume)
            except KeyboardInterrupt:
                journal.event("interrupted")
                if json_output is not None:
                    json_output.result({"status": "interrupted", "reason": "interrupted",
                                        "calls": runtime.calls if runtime is not None else 0, "home": str(home),
                                        "records": str(journal.directory)}, streaming=args.verbose)
                else:
                    report(f"Interrupted. Records: {journal.directory}")
                return 130
            except (ValueError, TypeError, OSError, RuntimeError):
                journal.finish("error")
                raise
            finally:
                client = getattr(model, "client", None)
                if client is not None:
                    client.close()
            try:
                journal.finish(result["status"])
                prune_records(log_dir, home, journal.directory, max_records,
                              resume_source=resume["source"] if resume else None)
            except Exception as error:
                warning = f"Run outcome unchanged; execution-record retention failed: {type(error).__name__}: {error}"
                try:
                    report(warning, file=sys.stderr)
                except (OSError, ValueError):
                    pass
                try:
                    journal.event("record_retention_warning", warning=warning)
                except (OSError, ValueError):
                    pass
            payload = {**result, "home": str(home), "records": str(journal.directory)}
            if interface is not None:
                interface.completed(payload)
            if json_output is not None:
                json_output.result(payload, streaming=args.verbose)
            else:
                report(json.dumps(payload))
            return 2 if result["status"] == "paused" else 0
    except (ValueError, TypeError, OSError, RuntimeError) as error:
        if interface is not None:
            report(f"bootstrap-graph: {error}", file=sys.stderr)
        else:
            report_error(error, args.json)
        return 1
