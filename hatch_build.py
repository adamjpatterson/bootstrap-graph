"""Keep local README links portable and resolve them for the PyPI description."""
from pathlib import Path, PurePosixPath
import re
import tarfile
from urllib.parse import quote, unquote, urlsplit

from hatchling.builders.hooks.plugin.interface import BuildHookInterface
from hatchling.metadata.plugin.interface import MetadataHookInterface


# Support the README's inline links, reference definitions and quoted HTML
# attributes. Skip fenced examples, inline code and HTML comments.
_TARGET = re.compile(
    r"^ {0,3}(?P<fence>`{3,}|~{3,})[^\n]*\n.*?^ {0,3}(?P=fence)[ \t]*$"
    r"|(?P<ticks>`+)[^\n]*?(?P=ticks)|<!--.*?-->"
    r"""|(?P<prefix>\]\(|^ {0,3}\[[^\]\n]+\]:[ \t]+|\b(?:src|href)\s*=\s*)"""
    r"""(?:(?P<quote>["'])(?P<html>[^"'\n]+)(?P=quote)|<(?P<angle>[^>\n]+)>"""
    r"""|(?P<plain>(?:[^\s()<>]|\([^()\n]*\))+))""",
    re.MULTILINE | re.DOTALL | re.IGNORECASE,
)
_IMAGES = {".png", ".svg", ".jpg", ".jpeg", ".gif", ".webp"}


def local_targets(text):
    for match in _TARGET.finditer(text):
        if not match["prefix"]:
            continue
        group = match.lastgroup
        url = match[group]
        parts = urlsplit(url)
        if not parts.path or parts.scheme or url.startswith("//"):
            continue
        path = PurePosixPath(unquote(parts.path))
        if path.is_absolute() or ".." in path.parts:
            raise ValueError(f"README link must stay inside the repository: {url}")
        yield match.span(group), path, parts


def package_readme(text, homepage):
    repo = urlsplit(homepage).path.strip("/")
    chunks = []
    offset = 0
    for (start, end), path, parts in local_targets(text):
        if path.suffix.lower() in _IMAGES:
            base = f"https://raw.githubusercontent.com/{repo}/main/"
        else:
            base = f"{homepage}/blob/main/"
        chunks.extend((text[offset:start], base + parts._replace(path=quote(str(path))).geturl()))
        offset = end
    return "".join([*chunks, text[offset:]])


class ReadmeHook(MetadataHookInterface):
    def update(self, metadata):
        source = (Path(self.root) / "README.md").read_text(encoding="utf-8")
        metadata["readme"] = {
            "content-type": "text/markdown",
            "text": package_readme(source, metadata["urls"]["Homepage"]),
        }


class SourceCheck(BuildHookInterface):
    """Validate the actual sdist. Docker builds only a wheel with minimal inputs."""

    def finalize(self, version, build_data, artifact_path):
        try:
            self.check_archive(artifact_path)
        except Exception:
            # Hatchling has already written this artifact when finalize runs.
            Path(artifact_path).unlink(missing_ok=True)
            raise

    @staticmethod
    def check_archive(artifact_path):
        with tarfile.open(artifact_path) as archive:
            files = {PurePosixPath(m.name.partition("/")[2]): m for m in archive if m.isfile()}
            if PurePosixPath("README.md") not in files:
                raise ValueError("README.md missing from sdist")
            text = archive.extractfile(files[PurePosixPath("README.md")]).read().decode("utf-8")
        missing = {str(path) for _, path, _ in local_targets(text) if path not in files}
        if missing:
            raise ValueError("README targets missing from sdist: " + ", ".join(sorted(missing)))
