#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
project="cloudprint-test-$(openssl rand -hex 6)"
compose=(docker compose -p "$project" -f dev/test.compose.yaml)
mkdir -p .local/tools-odoo
export TEST_USER="$(id -u):$(id -g)"

docker run --rm --user "$TEST_USER" -w /workspace --entrypoint bash \
    -v "$PWD/dev:/workspace/dev:ro" -v "$PWD/.local/tools-odoo:/workspace/.local/tools-odoo" \
    "${ODOO_IMAGE:-odoo:19.0}" dev/tools.sh
trap '"${compose[@]}" down -v' EXIT
"${compose[@]}" up -d --wait db
"${compose[@]}" run --rm --no-deps -T tests bash dev/verify.sh
