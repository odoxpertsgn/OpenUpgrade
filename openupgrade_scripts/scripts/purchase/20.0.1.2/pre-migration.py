# Copyright 2026 OdoXperts
# License AGPL-3.0 or later (https://www.gnu.org/licenses/agpl).

from openupgradelib import openupgrade


@openupgrade.migrate()
def migrate(env, version):
    # purchase.order.line.product_uom_id becomes uom_id (column rename, the SQL
    # constraints of the line use the new name in 20.0).
    if openupgrade.column_exists(env.cr, "purchase_order_line", "product_uom_id"):
        openupgrade.rename_fields(
            env,
            [
                (
                    "purchase.order.line",
                    "purchase_order_line",
                    "product_uom_id",
                    "uom_id",
                )
            ],
        )
    # incoterm_location and receipt_status move from purchase_stock to purchase
    openupgrade.update_module_moved_fields(
        env.cr,
        "purchase.order",
        ["incoterm_location", "receipt_status"],
        "purchase_stock",
        "purchase",
    )
