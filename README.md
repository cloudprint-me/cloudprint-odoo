<a href="https://cloudprint.me/"><img src="https://raw.githubusercontent.com/cloudprint-me/.github/main/assets/logo.svg" alt="CloudPrint" width="56" height="56"></a>

# CloudPrint for Odoo

[![CI](https://github.com/cloudprint-me/cloudprint-odoo/actions/workflows/ci.yml/badge.svg?branch=main&event=push)](https://github.com/cloudprint-me/cloudprint-odoo/actions/workflows/ci.yml?query=branch%3Amain) [![Odoo 19.0](https://img.shields.io/badge/Odoo-19.0-714B67)](https://www.odoo.com/documentation/19.0/) [![License: LGPL-3.0-only](https://img.shields.io/badge/license-LGPL--3.0--only-blue.svg)](https://github.com/cloudprint-me/cloudprint-odoo/blob/main/LICENSE)
[![Coverage 94.55%](https://img.shields.io/badge/coverage-94.55%25-blue)](https://github.com/cloudprint-me/cloudprint-odoo/actions/workflows/ci.yml?query=branch%3Amain)

Preview and print A4 packing slips from outgoing deliveries in Odoo Inventory. Save a default printer for each company or choose another one for a single delivery.

Direct connections to CloudPrint aren’t available yet. You can preview PDFs, but you’ll need a connector to print.

[Documentation](https://cloudprint.me/docs/) · [Account](https://my.cloudprint.me/) · [Odoo setup and troubleshooting](https://github.com/cloudprint-me/cloudprint-odoo/blob/main/docs/odoo.md)

![Odoo sends a packing slip to CloudPrint. CloudPrint Agent delivers it to the local printer.](https://raw.githubusercontent.com/cloudprint-me/.github/main/assets/print-flow.jpg)

## Install from source

Use Odoo Community 19.0 on Linux with Inventory, access to server add-ons and a running scheduler. Check the [PDF dependencies](https://github.com/cloudprint-me/cloudprint-odoo/blob/main/docs/odoo.md#server-requirements). Build with Python 3.11 or later. If you already have the source, run the last command from its root.

```sh
git clone --depth 1 https://github.com/cloudprint-me/cloudprint-odoo.git
cd cloudprint-odoo
python3 packaging/module.py
```

Extract `.local/dist/cloudprint_stock.zip` into a directory on Odoo’s `addons_path`. Restart Odoo, enable developer mode and run **Apps → Update Apps List**. Remove the **Apps** filter, search for **CloudPrint** and install `cloudprint_stock`.

## Preview without printing

Open **Inventory → Operations → Deliveries** and select an outgoing delivery with products. Click **Open PDF · A4** to check the items and quantities. You can do this before connecting an account.

## Connect a printer

![Install CloudPrint Agent, link the computer to your account and select a printer.](https://raw.githubusercontent.com/cloudprint-me/.github/main/assets/agent-setup.jpg)

1. [Connect CloudPrint Agent](https://cloudprint.me/docs/getting-started/) on a computer that can print to the device locally.
2. If the connector address isn’t already set, ask your Odoo administrator to [set `cloudprint_stock.connector_url`](https://github.com/cloudprint-me/cloudprint-odoo/blob/main/docs/odoo.md#connect-each-company) to the HTTPS address from your operator.
3. Switch to the delivery’s company. Open **Inventory → Configuration → CloudPrint** and click **Sign in to CloudPrint**. Approve access with the same account you linked to the computer.
4. Choose the printer and click **Save printer**. Skip **Test print** unless you want to send a real test page.

## Print one packing slip

On the delivery, click **Print packing slip**. Check the selected printer. Choose **Cancel** to stop or **Send to printer** to submit one real job.

Once the Odoo scheduler sends the job, refresh the delivery. **Accepted by CloudPrint** and a job ID confirm receipt. Check the printer for physical output.

After a timeout, check the [CloudPrint queue](https://my.cloudprint.me/) first. If needed, the original sender can click **Retry sending** to reuse the same PDF, printer and key. [When to retry or start a new job](https://github.com/cloudprint-me/cloudprint-odoo/blob/main/docs/odoo.md#resolve-a-printing-problem).

[Issues](https://github.com/cloudprint-me/cloudprint-odoo/issues) · [Security](https://github.com/cloudprint-me/.github/blob/main/SECURITY.md) · [Run the checks](https://github.com/cloudprint-me/cloudprint-odoo/blob/main/docs/odoo.md#run-the-checks)

## License

Copyright (c) 2026 CAR SOLUTIONS NETWORK SPÓŁKA Z OGRANICZONĄ ODPOWIEDZIALNOŚCIĄ<br>
Licensed under the GNU Lesser General Public License version 3 only

The license covers the CloudPrint module, tests, build tools and documentation in this repository. It does not cover the CloudPrint service or grant trademark rights.

[LGPLv3](https://github.com/cloudprint-me/cloudprint-odoo/blob/main/LICENSE) incorporates the terms of [GPLv3](https://github.com/cloudprint-me/cloudprint-odoo/blob/main/GPL-3.0.txt). Bundled fonts retain their own licenses. See [Onest](https://github.com/cloudprint-me/cloudprint-odoo/blob/main/addons/cloudprint_stock/static/src/Onest-OFL.txt) and [WenQuanYi Micro Hei](https://github.com/cloudprint-me/cloudprint-odoo/blob/main/addons/cloudprint_stock/report/fonts/COPYRIGHT).
