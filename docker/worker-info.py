#!/opt/bootstrap-graph/venv/bin/python -I
"""Read-only, allowlisted extended capability inventory. No network or environment dump."""
import argparse
import importlib.metadata
import json
import os
import shutil
import subprocess
import sys

COMMANDS = {
    'bash': ['--version'], 'python': ['--version'], 'node': ['--version'],
    'npm': ['--version'], 'git': ['--version'], 'curl': ['--version'],
    'file': ['--version'], 'rg': ['--version'], 'find': ['--version'],
    'tree': ['--version'], 'jq': ['--version'], 'gcc': ['--version'],
    'g++': ['--version'], 'make': ['--version'], 'pkg-config': ['--version'],
    'pdftotext': ['-v'], 'pdfinfo': ['-v'], 'sqlite3': ['--version'],
    'unzip': ['-v'], 'zip': ['-v'], 'pytest': ['--version'],
}
PACKAGES = ('beautifulsoup4', 'lxml', 'matplotlib', 'numpy', 'openpyxl',
            'pandas', 'pypdf', 'pytest', 'requests')


def inventory():
    commands = {}
    # Discovery probes use a small environment and a neutral working directory.
    probe_env = {key: os.environ[key] for key in
                 ("PATH", "HOME", "USER", "LOGNAME", "LANG") if key in os.environ}
    probe_env["PYTHONNOUSERSITE"] = "1"
    for name, arguments in COMMANDS.items():
        path = shutil.which(name)
        entry = {'available': False, 'path': path, 'version': None}
        if path:
            try:
                result = subprocess.run([path, *arguments], stdout=subprocess.PIPE,
                                        stderr=subprocess.STDOUT, text=True, timeout=10,
                                        env=probe_env, cwd="/")
                lines = result.stdout.strip().splitlines()
                entry.update(available=result.returncode == 0,
                             version='\n'.join(lines[:3])[:640] if lines else None)
            except (OSError, subprocess.TimeoutExpired):
                pass
        commands[name] = entry
    packages = {}
    for name in PACKAGES:
        try:
            packages[name] = importlib.metadata.version(name)
        except importlib.metadata.PackageNotFoundError:
            packages[name] = None
    return {
        'schema_version': 1, 'profile': 'extended-v1',
        'identity': {'uid': os.getuid(), 'gid': os.getgid()},
        'python': {'executable': sys.executable, 'version': sys.version.split()[0]},
        'commands': commands, 'python_packages': packages,
        'missing': [name for name, value in commands.items() if not value['available']]
                   + [name for name, value in packages.items() if value is None],
        'guidance': {
            'python': 'Use python; extended libraries are installed in its protected environment.',
            'javascript': 'Use node or npm. Put project-specific packages in the workspace.',
            'files': 'Keep retained artifacts in the configured worker workspace; /tmp is temporary.',
            'installation': 'The shared installation is read-only to the worker. Use a workspace-local virtual environment for additional Python dependencies.',
            'limits': 'No browser or OCR engine is included. Installed clients do not guarantee network access, source access, or credentials.',
        },
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--json', action='store_true', help='Print JSON (also the default)')
    parser.add_argument('--check', action='store_true', help='Exit nonzero if a required capability is missing')
    args = parser.parse_args()
    result = inventory()
    print(json.dumps(result, indent=2))
    return 1 if args.check and result['missing'] else 0


if __name__ == '__main__':
    raise SystemExit(main())
