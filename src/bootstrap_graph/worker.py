"""Trusted tool implementation. Execute this file as the worker, with Python -I.

All reads of worker-controlled paths happen here, including initial graph loading.
The API process never opens those paths with its own privileges.
"""
import fcntl
import hashlib
import json
import os
import signal
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from rdflib import Graph, URIRef, Literal
from rdflib.namespace import RDF, RDFS

from bootstrap_graph.archives import archive_name, is_revision_name


def parse_graph(text, base=None):
    if not isinstance(text, str) or not text.strip():
        raise ValueError("The graph must contain Turtle statements")
    graph = Graph().parse(data=text, format="turtle", publicID=base or "https://bootstrap.invalid/")
    if not len(graph):
        raise ValueError("The graph must contain at least one triple")
    return graph


def validate(state):
    graph = parse_graph(state["graph"], base=state.get("base_iri"))
    ns = "urn:bootstrap:"
    entries = list(graph.objects(URIRef(ns + "Process"), URIRef(ns + "entryPoint")))
    if len(entries) != 1 or not isinstance(entries[0], URIRef):
        raise ValueError("Exactly one IRI entry point is required")
    entry = entries[0]
    if (entry, RDF.type, URIRef(ns + "Operation")) not in graph:
        raise ValueError("Entry point must be declared an Operation")
    procedures = list(graph.objects(entry, URIRef(ns + "procedure")))
    if len(procedures) != 1 or not isinstance(procedures[0], Literal) or not str(procedures[0]).strip():
        raise ValueError("Entry point must have one nonempty procedure")
    return state


def atomic_json(path, value):
    data = json.dumps(value, ensure_ascii=False, indent=2) + "\n"
    fd, temporary = tempfile.mkstemp(prefix=".pending-", dir=path.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as stream:
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, path)
        directory = os.open(path.parent, os.O_RDONLY | os.O_DIRECTORY)
        try:
            os.fsync(directory)
        finally:
            os.close(directory)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)


def load_state(current):
    # Resolve once so a concurrent pointer switch cannot mix two revisions.
    revision = current.resolve(strict=True)
    metadata = json.loads((revision / "metadata.json").read_text(encoding="utf-8"))
    if metadata.get("format_version") != 2:
        raise ValueError("Unsupported state format: use the compatible Bootstrap Graph release; no conversion was made")
    return validate({**metadata, "graph": (revision / "graph.ttl").read_bytes().decode("utf-8"),
                     "locations": {"graph_path": str(revision / "graph.ttl")}})


def prune_revisions(directory, revision, max_revisions):
    """Keep the active revision and its nearest parents, never following archive links."""
    if max_revisions == 0:
        return
    revisions = directory / "revisions"
    if revisions.is_symlink():
        raise ValueError("Retention will not follow a revisions directory symlink")
    keep = set()
    cursor = revision
    for index in range(max_revisions):
        if cursor is None:
            break
        if (not isinstance(cursor, str) or not cursor
                or any(not c.isascii() or not (c.isalnum() or c in "-_") for c in cursor)):
            raise ValueError("Invalid revision identifier in retention chain")
        if cursor in keep:
            raise ValueError("Cycle in revision parent chain")
        path = revisions / cursor
        if path.is_symlink():
            raise ValueError("Retention will not follow a revision symlink")
        if not path.exists():
            if not keep:
                raise ValueError("Active revision is missing")
            break  # An older parent can already have been pruned.
        if not path.is_dir():
            raise ValueError("Revision is not a directory")
        keep.add(cursor)
        if index == max_revisions - 1:
            break
        metadata = json.loads((path / "metadata.json").read_text(encoding="utf-8"))
        if metadata.get("revision") != cursor:
            raise ValueError("Revision metadata does not match its directory")
        cursor = metadata.get("parent")
    if (directory / "current").resolve(strict=True) != (revisions / revision).resolve(strict=True):
        raise ValueError("Active revision changed before retention cleanup")
    for path in revisions.iterdir():
        if path.name in keep:
            continue
        # Only generated snapshot directories belong to this policy.
        if not is_revision_name(path.name):
            continue
        if path.is_symlink():
            raise ValueError("Retention will not remove a revision symlink")
        if path.is_dir():
            shutil.rmtree(path)


def save_state(directory, graph, parent, reason, base_iri=None, max_revisions=0, invocation_id=None,
               transaction_id=None):
    if type(max_revisions) is not int or max_revisions < 0:
        raise ValueError("max_revisions must be a nonnegative integer")
    state = validate({"format_version": 2, "revision": archive_name(), "parent": parent,
                      "graph": graph, "reason": reason, "base_iri": base_iri})
    if invocation_id is not None:
        state["invocation_id"] = invocation_id
    if transaction_id is not None:
        state["transaction_id"] = transaction_id
    revisions = directory / "revisions"
    revisions.mkdir(exist_ok=True, mode=0o700)
    revision = revisions / state["revision"]
    revision.mkdir(mode=0o700)
    with (revision / "graph.ttl").open("w", encoding="utf-8") as stream:
        stream.write(graph)
        stream.flush()
        os.fsync(stream.fileno())
    atomic_json(revision / "metadata.json", {k: v for k, v in state.items() if k != "graph"})
    descriptor = os.open(revisions, os.O_RDONLY | os.O_DIRECTORY)
    try:
        os.fsync(descriptor)
    finally:
        os.close(descriptor)
    # One atomic pointer switch activates the graph and metadata. Incomplete archives are harmless.
    pending = directory / (".current-" + state["revision"])
    try:
        pending.symlink_to(Path("revisions") / state["revision"], target_is_directory=True)
        os.replace(pending, directory / "current")
        descriptor = os.open(directory, os.O_RDONLY | os.O_DIRECTORY)
        try:
            os.fsync(descriptor)
        finally:
            os.close(descriptor)
    finally:
        if pending.is_symlink():
            pending.unlink()
    result = {**state, "locations": {"graph_path": str(revision.resolve(strict=True) / "graph.ttl")}}
    try:
        prune_revisions(directory, state["revision"], max_revisions)
    except Exception as error:
        result["retention_warning"] = (
            "Revision saved successfully, but retention cleanup failed: "
            f"{type(error).__name__}: {error}")
    return result


def read_graph_input(request):
    if "graph_text" in request:
        graph = request["graph_text"]
        base = request["base_iri"]
    else:
        graph_path = Path(request["graph_path"])
        graph = graph_path.read_text(encoding="utf-8")
        base = request.get("base_iri") or graph_path.absolute().as_uri()
    purpose = request.get("purpose")
    if purpose is not None:
        current = Path(request["state_dir"]) / "current"
        if current.exists() or current.is_symlink():
            raise ValueError("--purpose cannot replace existing active state")
        if not isinstance(purpose, str) or not purpose.strip():
            raise ValueError("Purpose must not be empty")
        from bootstrap_graph.graph_source import parse_source
        source = parse_source(graph, base)
        parsed = source.graph
        base = source.base  # Preserve an explicit custom workspace base across a Purpose edit.
        subject = URIRef("urn:bootstrap:Purpose")
        if not any(parsed.triples((subject, None, None))):
            raise ValueError("Starting graph must define urn:bootstrap:Purpose")
        parsed.set((subject, RDFS.comment, Literal(purpose)))
        graph = parsed.serialize(format="turtle", base=base)
    graph = f"@base <{base}> .\n" + graph
    validate({"graph": graph, "base_iri": base})
    return {"graph": graph, "base_iri": base}


def state_action(request):
    max_revisions = request.get("max_revisions", 0)
    if type(max_revisions) is not int or max_revisions < 0:
        raise ValueError("max_revisions must be a nonnegative integer")
    directory = Path(request["state_dir"])
    directory.mkdir(parents=True, exist_ok=True, mode=0o700)
    with (directory / ".lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        current = directory / "current"
        action = request["action"]
        if action == "read_state_optional":
            if current.is_symlink() and not current.exists():
                raise ValueError("Active state link is broken; inspect and repair it before initializing")
            return load_state(current) if current.exists() else None
        if action == "initialize":
            if current.is_symlink() and not current.exists():
                raise ValueError("Active state link is broken; inspect and repair it before initializing")
            if current.exists():
                return load_state(current)
            initial = read_graph_input(request)
            return save_state(directory, initial["graph"], None, "initial import", initial["base_iri"],
                              max_revisions=max_revisions, invocation_id=request.get("invocation_id"))
        if not current.exists():
            raise ValueError("State has not been initialized")
        state = load_state(current)
        if action == "read_state":
            return state
        if action == "save_graph":
            args = request["arguments"]
            if args.get("expected_revision") != state["revision"]:
                raise ValueError("Revision conflict: read_state before retrying")
            expected_digest = args.get("expected_digest")
            if (expected_digest != hashlib.sha256(state["graph"].encode("utf-8")).hexdigest()
                    or "expected_base" not in args or args["expected_base"] != state.get("base_iri")):
                raise ValueError("Source conflict: graph source or base IRI changed")
            transaction = args.get("transaction_id")
            if not isinstance(transaction, str) or not transaction or len(transaction) > 160:
                raise ValueError("Expected a Host graph transaction identifier")
            # Preserve the actual source, including comment payloads and unchanged prefix.
            return save_state(directory, args["source"], state["revision"], args["reason"],
                              state.get("base_iri"), max_revisions=max_revisions,
                              invocation_id=request.get("invocation_id"), transaction_id=transaction)
        raise ValueError("Unknown state operation")


def shell_action(request):
    args = request["arguments"]
    limit = request["output_limit"]
    with tempfile.TemporaryFile() as stdout, tempfile.TemporaryFile() as stderr:
        process = subprocess.Popen(["/bin/bash", "--noprofile", "--norc", "-c", args["command"]],
                                   cwd=request["workspace"], stdin=subprocess.DEVNULL,
                                   stdout=stdout, stderr=stderr, close_fds=True,
                                   start_new_session=True)
        timed_out = False
        try:
            process.wait(timeout=request["timeout"])
        except subprocess.TimeoutExpired:
            timed_out = True
        finally:
            try:
                os.killpg(process.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
            process.wait()
        result = {"returncode": process.returncode, "timed_out": timed_out}
        for name, stream in (("stdout", stdout), ("stderr", stderr)):
            stream.seek(0)
            data = stream.read(limit + 1)
            result[name] = data[:limit].decode("utf-8", errors="replace")
            result[name + "_truncated"] = len(data) > limit
        return result


def dispatch(request):
    if request["action"] == "read_graph_input":
        return read_graph_input(request)
    if request["action"] == "prepare_workspace":
        Path(request["workspace"]).mkdir(parents=True, exist_ok=True, mode=0o700)
        return {"workspace": request["workspace"]}
    if request["action"] == "shell":
        return shell_action(request)
    return state_action(request)


def main():
    os.umask(0o077)
    try:
        request = json.load(sys.stdin)
        result = {"ok": True, "result": dispatch(request)}
    except Exception as error:
        result = {"ok": False, "error": f"{type(error).__name__}: {error}"}
    print(json.dumps(result, ensure_ascii=False))


if __name__ == "__main__":
    main()
