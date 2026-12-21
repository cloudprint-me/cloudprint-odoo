#!/usr/bin/env bash
set -euo pipefail

# Use the Python ABI and CPU architecture of the Odoo image for both tools.
python3 -m pip install --no-cache-dir --disable-pip-version-check --only-binary=:all: \
    --target .local/tools-odoo --upgrade coverage==7.12.0 ruff==0.14.10
