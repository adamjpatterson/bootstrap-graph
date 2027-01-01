"""Check the package description separately from the local README."""
from pathlib import Path
import re
import tarfile
import tempfile
import unittest

from hatchling.builders.wheel import WheelBuilder

from hatch_build import SourceCheck, package_readme


ROOT = Path(__file__).resolve().parents[1]
HOME = "https://github.com/example/project"


class PackageReadmeTests(unittest.TestCase):
    def test_document_and_image_targets(self):
        source = """[Guide](./docs/guide.md#start)
[![Panel](docs/panel.png)](docs/panel.png)
<a href='LICENSE'><img src="docs/process.svg"></a>"""
        expected = """[Guide](https://github.com/example/project/blob/main/docs/guide.md#start)
[![Panel](https://raw.githubusercontent.com/example/project/main/docs/panel.png)](https://raw.githubusercontent.com/example/project/main/docs/panel.png)
<a href='https://github.com/example/project/blob/main/LICENSE'><img src="https://raw.githubusercontent.com/example/project/main/docs/process.svg"></a>"""
        self.assertEqual(package_readme(source, HOME), expected)

    def test_preserves_anchors_external_urls_and_code(self):
        source = """[Start](#start) [Web](https://example.com/) [Mail](mailto:test@example.org)
<img src="//example.com/panel.png"> `[Guide](guide.md)`
```markdown
[Guide](guide.md)
```"""
        self.assertEqual(package_readme(source, HOME), source)

    def test_reference_links_escaping_and_idempotence(self):
        source = """[Guide][manual]
[manual]: <docs/My Guide.md#start> "Title"
[diagram](./docs/diagram(2).SVG?v=2#section)
<img src='images/a%20b.png'>
[mail](mailto:me@example.org)"""
        rendered = package_readme(source, HOME)
        self.assertIn(f'<{HOME}/blob/main/docs/My%20Guide.md#start> "Title"', rendered)
        self.assertIn('/main/docs/diagram%282%29.SVG?v=2#section', rendered)
        self.assertIn("/main/images/a%20b.png", rendered)
        self.assertEqual(package_readme(rendered, HOME), rendered)

    def test_skip_other_code_and_comments(self):
        source = """~~~md
[example](missing.md)
~~~
``[example](missing.md)`` <!-- <img src="missing.png"> -->"""
        self.assertEqual(package_readme(source, HOME), source)

    def test_invalid_paths(self):
        for path in ("../private.md", "/home/other", "%2E%2E/secret"):
            with self.subTest(path=path), self.assertRaises(ValueError):
                package_readme(f"[outside]({path})", HOME)

    def test_missing_packaged_file(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "README.md").write_text("[guide](guide.md#intro)")
            (root / "guide.md").touch()
            archive = root / "example.tar.gz"
            with tarfile.open(archive, "w:gz") as out:
                out.add(root / "README.md", "example/README.md")
            hook = SourceCheck(directory, {}, None, None, "", "sdist")
            with self.assertRaisesRegex(ValueError, "guide.md"):
                hook.finalize("standard", {}, archive)
            self.assertFalse(archive.exists())

    def test_built_description_has_no_relative_targets(self):
        readme = ROOT / "README.md"
        before = readme.read_bytes()
        description = WheelBuilder(str(ROOT)).metadata.core.readme
        self.assertIn("/blob/main/docs/", description)
        self.assertIn("https://raw.githubusercontent.com/", description)
        targets = re.findall(r"""(?:\]\(|(?:href|src)=["'])([^)"']+)""", description)
        for target in targets:
            self.assertTrue(target.startswith(("#", "https://")), target)
        self.assertEqual(readme.read_bytes(), before)
