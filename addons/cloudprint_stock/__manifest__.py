{
    "name": "CloudPrint Packing Slips",
    "summary": "Preview and print A4 PDF packing slips for delivery orders in Odoo Inventory",
    "description": """
Open an outgoing delivery to preview its packing slip without a CloudPrint account.
The PDF shows the delivery reference, product names, SKUs and quantities.

Printing requires a CloudPrint account, a connector and CloudPrint Agent.
Set a default printer for each company or choose one for a single delivery.
Once you confirm, Odoo queues the PDF and sends it to CloudPrint with the selected
printer ID. The delivery shows whether CloudPrint accepted the job.
""",
    "version": "19.0.1.0.0",
    "author": "CloudPrint",
    "website": "https://cloudprint.me/",
    "category": "Supply Chain/Inventory",
    "license": "LGPL-3",
    "depends": ["stock"],
    "external_dependencies": {"python": ["reportlab", "requests", "Babel"]},
    "data": [
        "security/ir.model.access.csv",
        "security/rules.xml",
        "views/settings.xml",
        "views/print.xml",
    ],
    "assets": {
        "web.assets_backend": ["cloudprint_stock/static/src/cloudprint.css"],
    },
    "installable": True,
}
