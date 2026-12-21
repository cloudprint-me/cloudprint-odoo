#!/usr/bin/env bash
set -euo pipefail
export PYTHONPATH="$PWD/.local/tools-odoo"
export PYTHONDONTWRITEBYTECODE=1
export RUFF_NO_CACHE=true

.local/tools-odoo/bin/ruff check addons dev packaging
.local/tools-odoo/bin/ruff format --check addons dev packaging
python3 -m unittest discover -s packaging -v
python3 packaging/module.py
(cd .local/dist && sha256sum -c SHA256SUMS)

# Both invocations share only this disposable database and filestore.
work=$(mktemp -d)
python3 -m zipfile -e .local/dist/cloudprint_stock.zip "$work/addons"
printf '[options]\n' > "$work/odoo.conf"
export ODOO_RC="$work/odoo.conf"
options=(-d cp_test --data-dir="$work/data" --without-demo --stop-after-init --max-cron-threads=0 --http-interface=127.0.0.1)
export PGPORT="${PGPORT:-5432}"
wait-for-psql.py --timeout=30
odoo "${options[@]}" --addons-path="$work/addons" -i cloudprint_stock --no-http --load-language=ru_RU
python3 -m coverage run /usr/bin/odoo "${options[@]}" --addons-path="$PWD/addons" \
    -u cloudprint_stock --test-tags=/cloudprint_stock --log-level=test 2>&1 | tee .local/odoo-test.log
grep -Eq 'odoo.tests.result: 0 failed, 0 error\(s\) of [1-9][0-9]* tests' .local/odoo-test.log
python3 -m coverage report
python3 -m coverage xml
