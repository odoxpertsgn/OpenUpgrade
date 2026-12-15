# Copyright 2026 OdoXperts
# License AGPL-3.0 or later (https://www.gnu.org/licenses/agpl).

from openupgradelib import openupgrade

_renamed_fields = [
    ("stock.move", "stock_move", "product_uom", "uom_id"),
    ("stock.move.line", "stock_move_line", "product_uom_id", "uom_id"),
]


def _prefill_quantity_product_uom(cr):
    """
    Precreate and fill stock.move.quantity_product_uom (new, stored, computed)
    in SQL to avoid the ORM computing it move by move.
    Formula of _compute_quantity_product_uom and uom.uom._compute_quantity
    (20.0): quantity * factor of the move's UoM / factor of the product's UoM,
    rounded half up to the 'Product Unit' precision; empty or zero quantity
    -> 0; same UoM -> rounded quantity.
    uom.uom.factor is already up to date (uom is migrated before stock).
    """
    if openupgrade.column_exists(cr, "stock_move", "quantity_product_uom"):
        return
    openupgrade.logged_query(
        cr, "ALTER TABLE stock_move ADD COLUMN quantity_product_uom numeric"
    )
    openupgrade.logged_query(
        cr,
        """
        UPDATE stock_move m SET quantity_product_uom = CASE
            WHEN COALESCE(m.quantity, 0) = 0 THEN 0
            WHEN m.uom_id IS NULL THEN m.quantity
            WHEN m.uom_id = t.uom_id THEN round(m.quantity::numeric, d.dg)
            ELSE round(m.quantity::numeric * mu.factor / pu.factor, d.dg) END
        FROM product_product p
        JOIN product_template t ON t.id = p.product_tmpl_id
        LEFT JOIN uom_uom pu ON pu.id = t.uom_id
        CROSS JOIN (SELECT COALESCE((SELECT digits FROM decimal_precision
                                     WHERE name = 'Product Unit'), 2) AS dg) d,
        uom_uom mu
        WHERE p.id = m.product_id AND mu.id = COALESCE(m.uom_id, t.uom_id)
        """,
    )


@openupgrade.migrate()
def migrate(env, version):
    cr = env.cr
    # stock.scrap is merged into stock.move in 20.0. Not handled yet: stop if
    # there are scrap records rather than lose them silently.
    if openupgrade.table_exists(cr, "stock_scrap"):
        cr.execute("SELECT count(*) FROM stock_scrap")
        n = cr.fetchone()[0]
        if n:
            raise NotImplementedError(
                f"{n} stock.scrap record(s): their merge into stock.move "
                "is not written yet."
            )
    # stock.move.product_uom and stock.move.line.product_uom_id become uom_id
    # (same meaning: UoM of the line). Without the rename, the ORM would create
    # an empty uom_id and compute it from the product, which would be wrong for
    # moves entered in another UoM.
    if openupgrade.column_exists(cr, "stock_move", "product_uom"):
        openupgrade.rename_fields(env, _renamed_fields)
    # product.template.tracking: the 'none' value is removed (False means
    # tracking by quantity).
    openupgrade.logged_query(
        cr, "UPDATE product_template SET tracking = NULL WHERE tracking = 'none'"
    )
    _prefill_quantity_product_uom(cr)
