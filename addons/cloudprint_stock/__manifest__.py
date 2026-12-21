{
    "name": "CloudPrint — лист сборки",
    "summary": "Печать листа сборки А4 из отгрузки Odoo",
    "version": "19.0.1.0.0",
    "author": "CloudPrint",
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
