# Copyright 2026 OdoXperts
# License AGPL-3.0 or later (https://www.gnu.org/licenses/agpl).

from openupgradelib import openupgrade

_renamed_xmlids = [
    (
        "stock_account.action_report_stock_valuation",
        "account.action_report_stock_valuation",
    ),
    (
        "stock_account.ir_cron_post_stock_valuation",
        "account.ir_cron_post_stock_valuation",
    ),
]

_moved_fields = {
    "account.account": ["account_stock_expense_id", "account_stock_variation_id"],
    "account.move.line": ["cogs_origin_id"],
    "product.category": [
        "account_stock_variation_id",
        "property_cost_method",
        "property_price_difference_account_id",
        "property_stock_journal",
        "property_stock_valuation_account_id",
        "property_valuation",
    ],
    "product.product": ["cost_method", "valuation"],
    "product.template": ["cost_method", "valuation"],
    "res.company": [
        "account_stock_journal_id",
        "account_stock_valuation_id",
        "cost_method",
        "inventory_period",
        "inventory_valuation",
    ],
}


def _guard(cr, label, query):
    """
    Stop the migration if records exist that this script cannot migrate yet
    """
    cr.execute(query)
    n = cr.fetchone()[0]
    if n:
        raise NotImplementedError(
            f"{label}: {n} record(s), 20.0 migration not written yet."
        )


def _prefill_computed(env):
    """
    Precreate and fill new stored computed fields in SQL to avoid the ORM
    computing them record by record. The formulas follow the 20.0 compute
    methods:

    - account.move.document_tax_mode (_compute_document_tax_mode): the
      company's account_price_include for invoices, refunds and receipts,
      empty for other moves;
    - account.payment.commercial_partner_id:
      partner_id.commercial_partner_id;
    - account.payment.return_partner_bank_id
      (_compute_available_partner_bank_ids, then
      _compute_return_partner_bank_id): for inbound payments, the first
      active bank account (sequence, id) of the commercial partner, without
      company or of the payment's company; for outbound payments, the bank
      account of the journal;
    - account.payment.transaction_uuid: column created empty (the base
      compute method does nothing, only payment modules override it).
    """
    cr = env.cr
    if not openupgrade.column_exists(cr, "account_move", "document_tax_mode"):
        openupgrade.logged_query(
            cr, "ALTER TABLE account_move ADD COLUMN document_tax_mode varchar"
        )
        openupgrade.logged_query(
            cr,
            """
            UPDATE account_move m SET document_tax_mode = c.account_price_include
            FROM res_company c
            WHERE c.id = m.company_id
              AND m.move_type IN ('out_invoice', 'out_refund', 'out_receipt',
                                  'in_invoice', 'in_refund', 'in_receipt')
            """,
        )
    if not openupgrade.column_exists(cr, "account_payment", "commercial_partner_id"):
        openupgrade.logged_query(
            cr, "ALTER TABLE account_payment ADD COLUMN commercial_partner_id int4"
        )
        openupgrade.logged_query(
            cr,
            """
            UPDATE account_payment p
            SET commercial_partner_id = rp.commercial_partner_id
            FROM res_partner rp WHERE rp.id = p.partner_id
            """,
        )
    if not openupgrade.column_exists(cr, "account_payment", "return_partner_bank_id"):
        openupgrade.logged_query(
            cr, "ALTER TABLE account_payment ADD COLUMN return_partner_bank_id int4"
        )
        openupgrade.logged_query(
            cr,
            """
            UPDATE account_payment p SET return_partner_bank_id = j.bank_account_id
            FROM account_journal j
            WHERE j.id = p.journal_id AND p.payment_type = 'outbound'
              AND j.bank_account_id IS NOT NULL
            """,
        )
        openupgrade.logged_query(
            cr,
            """
            UPDATE account_payment p SET return_partner_bank_id = (
                SELECT b.id FROM res_partner_bank b
                WHERE b.partner_id = rp.commercial_partner_id AND b.active
                  AND (b.company_id IS NULL OR b.company_id = p.company_id)
                ORDER BY b.sequence, b.id LIMIT 1)
            FROM res_partner rp
            WHERE rp.id = p.partner_id AND p.payment_type = 'inbound'
            """,
        )
    if not openupgrade.column_exists(cr, "account_payment", "transaction_uuid"):
        openupgrade.logged_query(
            cr, "ALTER TABLE account_payment ADD COLUMN transaction_uuid varchar"
        )


@openupgrade.migrate()
def migrate(env, version):
    cr = env.cr
    # Not handled yet: journal groups (inverted logic between 19.0 and 20.0),
    # accounts on tax groups (fields removed), account groups (model removed).
    # Stop rather than lose data silently.
    if openupgrade.table_exists(cr, "account_journal_group"):
        _guard(
            cr, "account.journal.group", "SELECT count(*) FROM account_journal_group"
        )
    if openupgrade.column_exists(cr, "account_tax_group", "tax_payable_account_id"):
        _guard(
            cr,
            "account.tax.group with accounts",
            """SELECT count(*) FROM account_tax_group
               WHERE tax_payable_account_id IS NOT NULL
                  OR tax_receivable_account_id IS NOT NULL
                  OR advance_tax_payment_account_id IS NOT NULL""",
        )
    if openupgrade.table_exists(cr, "account_group"):
        _guard(cr, "account.group", "SELECT count(*) FROM account_group")
    # Records and fields moved from stock_account to account. The client
    # action is not renamed by the ORM: it would be created again and violate
    # the unique constraint on its path 'stock-valuation-closing'.
    openupgrade.rename_xmlids(cr, _renamed_xmlids)
    for model, fields in _moved_fields.items():
        openupgrade.update_module_moved_fields(
            cr, model, fields, "stock_account", "account"
        )
    # account.payment.state 'in_process' (posted, not reconciled) is removed in
    # 20.0: set it to 'paid', post-migration recomputes paid -> reconciled.
    openupgrade.logged_query(
        cr, "UPDATE account_payment SET state = 'paid' WHERE state = 'in_process'"
    )
    _prefill_computed(env)
