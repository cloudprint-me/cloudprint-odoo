"""Build and verify a reproducible installation archive, without requiring Odoo."""

import argparse
import ast
import hashlib
import json
import runpy
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

MODULE = Path(__file__).resolve().parents[1] / "addons" / "cloudprint_stock"
DEFAULT_OUTPUT = Path(".local/dist/cloudprint_stock.zip")
connector_origin = runpy.run_path(str(MODULE / "origin.py"))["connector_origin"]

# Ship only runtime files and their licenses, including from a local development checkout.
FILES = """
LICENSE GPL-3.0.txt
__init__.py __manifest__.py client.py config.py connection.py controllers.py defaults.py
locales.py origin.py settings.py
models/__init__.py models/company.py models/job.py models/picking.py models/wizard.py
report/__init__.py report/picking.py report/slip.py
report/fonts/COPYRIGHT report/fonts/LICENSE-Apache-2.0 report/fonts/wqy-microhei.ttc
security/ir.model.access.csv security/rules.xml views/print.xml views/settings.xml
static/description/icon.png
static/src/Onest-Cyrillic.woff2 static/src/Onest-Latin.woff2 static/src/Onest-OFL.txt
static/src/cloudprint.css static/src/settings.css static/src/settings.js static/src/start.js
""".split()


def package_files(origin: str | None) -> dict[str, bytes]:
    languages = runpy.run_path(str(MODULE / "locales.py"))["LANGUAGES"]
    names = FILES + [f"static/locales/{lang}.json" for lang in languages]
    names += [f"i18n/{lang}.po" for lang in languages if lang != "en"]
    files = {}
    for name in sorted(names):
        source = MODULE / name
        if source.resolve() != source or not source.is_file():
            raise ValueError(f"Missing file or symlink: {name}")
        files[name] = source.read_bytes()
    if origin is not None:
        files["defaults.py"] = f"CONNECTOR_URL = {connector_origin(origin)!r}\n".encode()

    manifest = ast.literal_eval(files["__manifest__.py"].decode())
    for resource in manifest["data"] + manifest["assets"]["web.assets_backend"]:
        if resource.removeprefix(MODULE.name + "/") not in files:
            raise ValueError(f"Missing manifest resource: {resource}")
    keys = json.loads(files["static/locales/en.json"]).keys()
    for lang in languages:
        messages = json.loads(files[f"static/locales/{lang}.json"])
        if messages.keys() != keys or not all(isinstance(s, str) and s.strip() for s in messages.values()):
            raise ValueError(f"Incomplete catalog: {lang}")
    return {f"{MODULE.name}/{name}": data for name, data in files.items()}


def build(output: Path, origin: str | None = None) -> None:
    files = package_files(origin)
    output.parent.mkdir(exist_ok=True, parents=True)
    with ZipFile(output, "w") as archive:
        for name, data in files.items():
            entry = ZipInfo(name)  # fixed timestamp, independent of the checkout
            entry.create_system = 3
            entry.external_attr = 0o100644 << 16
            archive.writestr(entry, data, compress_type=ZIP_DEFLATED)
    with ZipFile(output) as archive:
        if archive.namelist() != list(files) or any(archive.read(k) != v for k, v in files.items()):
            raise ValueError("Invalid archive contents")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--connector-url", help="HTTPS origin of the registered production connector")
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    args = parser.parse_args()
    try:
        build(args.output, args.connector_url)
    except ValueError as exc:
        parser.error(str(exc))
    if args.output == DEFAULT_OUTPUT:
        with args.output.open("rb") as archive:
            digest = hashlib.file_digest(archive, "sha256").hexdigest()
        args.output.with_name("SHA256SUMS").write_text(f"{digest}  {args.output.name}\n", encoding="ascii")
    print(args.output.resolve())


if __name__ == "__main__":
    main()
