"""Inspect synthetic build contexts with the Docker CLI and a private mock socket.

Run with python tests/extended_context_smoke.py. Requires a Linux Docker CLI
supporting DOCKER_BUILDKIT=0. No daemon, image, container or network is used.
"""
import http.server
import io
from pathlib import Path
import shutil
import socketserver
import subprocess
import tarfile
import tempfile
import threading


ALLOWED = {
    ".dockerignore", "Dockerfile", "hatch_build.py", "README.md", "src/example.py",
    "docker/extended.Dockerfile", "docker/extended-requirements.txt",
    "docker/worker-info.py",
}
EXCLUDED = {
    ".env", ".git/config", ".instances/sample/runtime.toml", ".agents/skills/example",
    "docker/.env", "docker/nested/instance/runtime.toml", "docker/unlisted.md",
    "docker/__pycache__/worker-info.pyc", "src/__pycache__/example.pyc",
}


class Capture(http.server.BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def respond(self, body=b""):
        self.send_response(200)
        self.send_header("API-Version", "1.51")
        self.send_header("OSType", "linux")
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_HEAD(self):
        self.respond()

    def do_GET(self):
        self.respond(b"OK" if self.path.endswith("_ping") else b'{"ApiVersion":"1.51","Os":"linux"}')

    def do_POST(self):
        # The legacy CLI sends a tar archive, usually with chunked encoding.
        body = io.BytesIO()
        if self.headers.get("Transfer-Encoding") == "chunked":
            while size := int(self.rfile.readline().strip(), 16):
                body.write(self.rfile.read(size))
                self.rfile.read(2)
            self.rfile.readline()
        else:
            body.write(self.rfile.read(int(self.headers["Content-Length"])))
        body.seek(0)
        with tarfile.open(fileobj=body, mode="r:*") as archive:
            self.server.files = {entry.name for entry in archive if entry.isfile()}
        self.respond(b'{"stream":"Captured synthetic context"}\n')


def main():
    docker = shutil.which("docker")
    if not docker:
        raise SystemExit("Install a Docker CLI with legacy builder support.")
    with tempfile.TemporaryDirectory(dir="/tmp") as temporary:
        base = Path(temporary)
        context = base / "context"
        for name in ALLOWED | EXCLUDED:
            path = context / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text("FROM scratch\n")
        # Only the ignore rules come from the checkout. All other files are synthetic.
        shutil.copyfile(Path(__file__).resolve().parents[1] / ".dockerignore", context / ".dockerignore")
        sock = str(base / "capture.sock")
        env = {"HOME": temporary, "DOCKER_CONFIG": temporary, "DOCKER_BUILDKIT": "0",
               "DOCKER_HOST": "unix://" + sock, "PATH": "/usr/bin:/bin"}
        with socketserver.UnixStreamServer(sock, Capture) as server:
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            try:
                for recipe in ("Dockerfile", "docker/extended.Dockerfile"):
                    server.files = set()
                    result = subprocess.run([docker, "build", "-f", recipe, "."], cwd=context,
                                            env=env, capture_output=True, text=True, timeout=15)
                    if result.returncode:
                        raise SystemExit(f"Docker CLI capture failed for {recipe}: {result.stderr}")
                    if server.files != ALLOWED:
                        raise SystemExit(f"{recipe} extra={sorted(server.files - ALLOWED)} "
                                         f"missing={sorted(ALLOWED - server.files)}")
            finally:
                server.shutdown()
                thread.join()
    print("PASS: both synthetic contexts contain only the expected files")


if __name__ == "__main__":
    main()
