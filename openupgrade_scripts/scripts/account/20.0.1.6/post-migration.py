# Copyright 2026 OdoXperts
# License AGPL-3.0 or later (https://www.gnu.org/licenses/agpl).

import logging

from openupgradelib import openupgrade

_logger = logging.getLogger(__name__)
LOT = 5000


@openupgrade.migrate()
def migrate(env, version):
    cr = env.cr
    # account.move.checked (removed) -> review_state (new, required, default
    # 'no_review'): a move not checked in 19.0 becomes 'todo'. Checked moves
    # keep the default 'no_review': in 19.0 'checked' was True by default, it
    # did not mean a human review.
    if openupgrade.column_exists(cr, "account_move", "checked"):
        openupgrade.logged_query(
            cr,
            "UPDATE account_move SET review_state = 'todo' "
            "WHERE checked IS FALSE AND review_state = 'no_review'",
        )
    # account.move.line.deductible_amount (percentage, default 100) ->
    # deductible_percentage (fraction, default 1.0): only lines that differ
    # from 100.
    if openupgrade.column_exists(cr, "account_move_line", "deductible_amount"):
        openupgrade.logged_query(
            cr,
            "UPDATE account_move_line "
            "SET deductible_percentage = deductible_amount / 100.0 "
            "WHERE deductible_amount IS NOT NULL AND deductible_amount <> 100",
        )
    # account.payment.state: recompute paid -> reconciled with the 20.0 method
    # (_compute_state), in batches, for 'paid' payments that have a move.
    cr.execute(
        "SELECT id FROM account_payment "
        "WHERE state = 'paid' AND move_id IS NOT NULL ORDER BY id"
    )
    ids = [r[0] for r in cr.fetchall()]
    Payment = env["account.payment"]
    field = Payment._fields["state"]
    for i in range(0, len(ids), LOT):
        lot = Payment.browse(ids[i : i + LOT])
        env.add_to_compute(field, lot)
        lot.flush_recordset(["state"])
        env.invalidate_all()
        _logger.info(
            "account.payment.state recomputed: %s / %s",
            min(i + LOT, len(ids)),
            len(ids),
        )
