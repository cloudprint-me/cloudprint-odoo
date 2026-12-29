import ast
import hashlib
import subprocess
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZipFile

from module import MODULE, build


class ModuleArchiveTest(unittest.TestCase):
    def setUp(self):
        root = self.enterContext(TemporaryDirectory())
        self.root = Path(root)
        self.archive = self.root / "cloudprint_stock.zip"

    def test_only_runtime_files_and_reproducible_output(self):
        build(self.archive)
        first = self.archive.read_bytes()
        build(self.archive)
        self.assertTrue(first == self.archive.read_bytes())
        with ZipFile(self.archive) as archive:
            names = set(archive.namelist())
            expected = {
                path.relative_to(MODULE.parent).as_posix()
                for path in MODULE.rglob("*")
                if path.is_file()
                and not {"tests", "__pycache__"}.intersection(path.relative_to(MODULE).parts)
                and not path.name.startswith(".")
            }
            self.assertEqual(names, expected)
            manifest = ast.literal_eval(archive.read("cloudprint_stock/__manifest__.py").decode())
            self.assertEqual(manifest["license"], "LGPL-3")
            for name in (
                "LICENSE",
                "GPL-3.0.txt",
                "static/src/Onest-OFL.txt",
                "report/fonts/COPYRIGHT",
                "report/fonts/LICENSE-Apache-2.0",
            ):
                self.assertEqual(archive.read(f"cloudprint_stock/{name}"), (MODULE / name).read_bytes())
            self.assertTrue(manifest["installable"])
            self.assertTrue(manifest["version"].startswith("19.0."))
            self.assertIn("stock", manifest["depends"])
            for name in names:
                if name.endswith(".py"):
                    source = archive.read(name)
                    self.assertNotIn(b"http://", source, name)
                    compile(source, name, "exec")

    def test_public_origin_only(self):
        build(self.archive, "https://print.example.test:8443/")
        with ZipFile(self.archive) as archive:
            self.assertEqual(
                archive.read("cloudprint_stock/defaults.py"),
                b"CONNECTOR_URL = 'https://print.example.test:8443'\n",
            )

    def test_invalid_origin_rejected_before_writing(self):
        for url in (
            "http://example.test",
            "https://user@example.test",
            "https://@example.test",
            "https://example.test:bad",
            "https://api..example.test",
            "https://[::1]example.test",
            "https://example.test:0",
            "https://example.test//",
            "https://example.test:99999",
            "https://example.test/path",
            "https://example.test?token=secret",
            "https://example.test#fragment",
            "https://bad host",
        ):
            with self.subTest(url=url), self.assertRaises(ValueError):
                build(self.archive, url)
        self.assertFalse(self.archive.exists())

    def test_operator_build_refreshes_default_checksum(self):
        builder = Path(__file__).with_name("module.py").resolve()
        output = self.root / ".local/dist/cloudprint_stock.zip"
        for args in ([], ["--connector-url", "https://print.example.test"]):
            subprocess.run(
                [sys.executable, str(builder), *args], cwd=self.root, check=True, capture_output=True
            )
            digest = hashlib.sha256(output.read_bytes()).hexdigest()
            self.assertEqual(output.with_name("SHA256SUMS").read_text(), f"{digest}  {output.name}\n")
