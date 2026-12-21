from babel.numbers import format_decimal
from odoo.exceptions import UserError

from ..locales import catalog, print_language
from .slip import build_slip


def packing_slip(picking) -> bytes:
    moves = picking.move_ids.filtered(lambda move: move.state != "cancel")
    if not moves:
        raise UserError("В отгрузке нет товаров для сборки.")
    unit = picking.env.ref("uom.product_uom_unit")
    lang = print_language(picking.company_id)
    rows = []
    for move in moves:
        product = move.product_id.with_context(display_default_code=False)
        amount = format_decimal(move.product_uom_qty, locale=lang, decimal_quantization=False)
        unit_name = catalog(lang)["unit"] if move.product_uom == unit else move.product_uom.display_name
        rows.append((product.display_name, product.default_code or "—", f"{amount} {unit_name}"))
    return build_slip(picking.name, rows, lang)
