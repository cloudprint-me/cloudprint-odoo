from unittest.mock import Mock

from odoo import Command

PRINTER = "452d1ba3-ef20-4b3b-bb16-10aa5be8cd01"
RECEIPT = "bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb"


def printer(printer_id=PRINTER, name="Warehouse"):
    return {"printer_id": printer_id, "name": name, "status": "online", "agent_name": None}


def response(data, status=200):
    return Mock(status_code=status, json=Mock(return_value=data))


def make_picking(company):
    product = company.env["product.product"].create({"name": "Box <A> & 纸", "default_code": "SKU-1"})
    warehouse = company.env["stock.warehouse"].search([("company_id", "=", company.id)], limit=1)
    locations = {
        "location_id": warehouse.lot_stock_id.id,
        "location_dest_id": company.env.ref("stock.stock_location_customers").id,
    }
    return (
        company.env["stock.picking"]
        .with_company(company)
        .create(
            {
                **locations,
                "picking_type_id": warehouse.out_type_id.id,
                "move_ids": [
                    Command.create(
                        {
                            **locations,
                            "product_id": product.id,
                            "product_uom_qty": 2,
                            "product_uom": product.uom_id.id,
                        }
                    )
                ],
            }
        )
    )
