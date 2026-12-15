# Copyright 2026 OdoXperts
# License AGPL-3.0 or later (https://www.gnu.org/licenses/agpl).

from openupgradelib import openupgrade

_moved = [
    ("sale.order", ["delivery_status", "incoterm", "incoterm_location"], "sale_stock"),
    (
        "sale.order.line",
        [
            "display_qty_widget",
            "is_storable",
            "qty_available_today",
            "scheduled_date",
            "virtual_available_at_date",
        ],
        "sale_stock",
    ),
    ("sale.order", ["amount_unpaid"], "pos_sale"),
    ("product.template", ["sale_delay"], "stock"),
    ("product.product", ["sale_delay"], "stock"),
]


def _sale_delay_company_dependent(cr):
    """
    product.template.sale_delay (integer) becomes company_dependent (jsonb
    {"<company_id>": value}). The ORM cannot convert the column (integer ->
    jsonb). The 19.0 value applied to all companies: copy it for each company,
    only when it differs from 0 (the default). The old column is kept under a
    legacy name.
    """
    cr.execute(
        "SELECT data_type FROM information_schema.columns "
        "WHERE table_name = 'product_template' AND column_name = 'sale_delay'"
    )
    row = cr.fetchone()
    if not row or row[0] == "jsonb":
        return
    legacy = openupgrade.get_legacy_name("sale_delay")
    openupgrade.rename_columns(cr, {"product_template": [("sale_delay", legacy)]})
    openupgrade.logged_query(
        cr, "ALTER TABLE product_template ADD COLUMN sale_delay jsonb"
    )
    openupgrade.logged_query(
        cr,
        f"""
        UPDATE product_template
        SET sale_delay = (
            SELECT jsonb_object_agg(c.id::text, {legacy}) FROM res_company c
        )
        WHERE {legacy} IS NOT NULL AND {legacy} <> 0
        """,
    )


@openupgrade.migrate()
def migrate(env, version):
    # Fields moved from sale_stock, pos_sale and stock to sale
    for model, fields, old in _moved:
        openupgrade.update_module_moved_fields(env.cr, model, fields, old, "sale")
    _sale_delay_company_dependent(env.cr)
    # sale.action_accrued_revenue_entry_sale_order_line changes model
    # (ir.actions.act_window in 19.0, ir.actions.server in 20.0): delete the
    # old action so that the 20.0 XML file creates it again (otherwise
    # ParseError "found record of different model").
    env.cr.execute(
        "SELECT 1 FROM ir_model_data WHERE module = 'sale' "
        "AND name = 'action_accrued_revenue_entry_sale_order_line' "
        "AND model = 'ir.actions.act_window'"
    )
    if env.cr.fetchone():
        openupgrade.delete_records_safely_by_xml_id(
            env, ["sale.action_accrued_revenue_entry_sale_order_line"]
        )
