# Set up CloudPrint in Odoo Inventory

[Quick start](https://github.com/cloudprint-me/cloudprint-odoo#install-from-source) · [CloudPrint account](https://my.cloudprint.me/) · [Printer troubleshooting](https://cloudprint.me/docs/troubleshooting/)

## Server requirements

Use Odoo Community 19.0 on Linux with Inventory (`stock`), a server add-ons directory and a running Odoo scheduler. Serve Odoo over HTTPS for account sign-in.

- The Odoo Python environment needs ReportLab, Babel and requests.
- Install DejaVu Sans and FriBidi on the Odoo server. The Debian and Ubuntu packages are `fonts-dejavu-core` and `libfribidi0`. The add-on includes a font for Chinese, Japanese and Korean.
- Building the ZIP requires Python 3.11 or later with the standard library. If you received a built ZIP, skip the source build.

After the [source build](https://github.com/cloudprint-me/cloudprint-odoo#install-from-source), run this command from the repository root on Linux to check the archive.

```sh
(cd .local/dist && sha256sum -c SHA256SUMS)
```

Extract the ZIP on the server. For example, if `/opt/odoo/custom-addons` is on `addons_path`, Odoo should be able to read `/opt/odoo/custom-addons/cloudprint_stock/__manifest__.py`. Restart Odoo and update the apps list. Remove the **Apps** filter and search for **CloudPrint Packing Slips**.

## Connect each company

1. Ask your integration operator for the connection service’s HTTPS address. The service runs separately from Odoo. The add-on can preview a packing slip without it.
2. As an administrator in developer mode, go to **Settings → Technical → Parameters → System Parameters**. Create or edit `cloudprint_stock.connector_url`. Enter the supplied HTTPS origin, such as `https://relay.example.test`, with no path, query or credentials. This setting applies to the database.
3. Select the company and open **Inventory → Configuration → CloudPrint**. The Configuration menu requires Inventory manager access. Administrators with Inventory access can also click **Set up CloudPrint** on an outgoing delivery.
4. Check the company name. Click **Sign in to CloudPrint**, verify the Odoo address and approve access to printers, documents and print jobs. Finish in the same browser within ten minutes before connecting another company.
5. Check **Connected account**, select an online printer and click **Save printer**. Under **Print language**, **Automatic** uses the company language. You can choose a different language for the PDF.

When changing accounts, use **Manage account**. Changing accounts clears the saved printer. Signing back in to the same account with the same server settings keeps it. Resolve outstanding jobs before disconnecting.

### Server addresses

Odoo uses `https://public-api.cloudprint.me` for printing and the connection service opens `https://my.cloudprint.me` for sign-in. Leave these defaults in place unless your operator provides a different pair of trusted addresses.

For a custom deployment, set `CLOUDPRINT_API_URL` and `CLOUDPRINT_ACCOUNT_URL` in the Odoo server environment. Use complete HTTPS origins, with an optional port and no credentials, path, query or fragment. The operator must configure the same addresses on the connection service.

Resolve pending jobs before changing any address, including the connection service address. Restart the Odoo workers after a change and sign in again for each company. To retry an earlier job, restore its original addresses and account first.

## Try a delivery

In **Inventory → Operations → Deliveries**, open an outgoing delivery with products. For example, if it lists two boxes and one pair of gloves, click **Open PDF · A4** and check both SKUs and quantities. The preview creates no print job.

To check the destination, click **Print packing slip**. Review the selected printer even if you saved a default. If the saved printer is missing from the list, Odoo preselects another one. **Cancel** closes the window. **Send to printer** queues the current packing slip. Choosing a different printer here leaves the company default unchanged.

## Resolve a printing problem

| What you see | What to do |
| --- | --- |
| Missing packing slip controls | Check that the delivery is outgoing and has not been cancelled. Activate its company and check your Inventory access. |
| **Open PDF · A4** is available but **Print packing slip** is missing | Ask an administrator to connect CloudPrint for this company. Sending also requires permission to edit the delivery. |
| No printers | Check that you signed in to the correct account. Confirm that the printer works locally and that CloudPrint Agent is connected to that account. Click **Refresh**. |
| **Queued** | Refresh the delivery. If it stays queued, ask the administrator to check the Odoo scheduler. |
| **Sending failed** after a timeout, conflict, server error or missing receipt | Check the [CloudPrint queue](https://my.cloudprint.me/) before trying again. If needed, the original sender can click **Retry sending**. Restore the original account first if it changed. Odoo reuses the saved PDF, printer and idempotency key even if the delivery has changed. |
| CloudPrint explicitly rejected the first document submission | For HTTP 400, 413, 415 or 422 on the first print request, review the PDF and printer. Correct the delivery if necessary and use **Print packing slip** again. Odoo creates a new PDF and key. |
| **Accepted by CloudPrint** | Use the job ID to check progress in CloudPrint. Confirming another print from a new window creates a separate job. |

**Test print** on the settings page sends a real job to the saved printer without a second confirmation. If the response is lost, check the queue before trying again. Keep the same browser session, connection, printer and print language so Odoo can reuse the test key.

## Update the module

Back up the database and filestore. Stop the Odoo workers, replace the `cloudprint_stock` directory with the freshly extracted one and run the update as the Odoo service user. For a system installation, set `ODOO_DB` to the database name and use your Odoo configuration path.

```sh
odoo -c /etc/odoo/odoo.conf -d "${ODOO_DB:?Set ODOO_DB to your database name}" -u cloudprint_stock --stop-after-init --no-http
```

Restart the workers and preview a delivery to check the update.

## Run the checks

From the source root, run the following command with Docker, Compose v2, Bash and OpenSSL installed.

```sh
./dev/check.sh
```

The script runs Ruff and packaging tests, installs the ZIP in a fresh PostgreSQL database and runs the add-on tests during an Odoo update. It uses simulated service responses and sends no jobs to a real printer. The coverage report is written to `.local/coverage.xml`.
