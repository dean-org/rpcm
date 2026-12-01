"""The currency RPCMS shows amounts in — configured, never compiled in.

WHY THIS EXISTS
  Every amount in this addon used to say UGX, written into field labels and
  into the sentences the programme page shows. RPCMS is built for Uganda, but
  nothing about the system is Ugandan: the same build run for another country
  would have shown that country's money labelled UGX, which is worse than
  showing no currency at all.

WHERE THE VALUE COMES FROM
  `ir.config_parameter` `rpcms.currency_code`, which an administrator changes
  in Settings › Technical › System Parameters — no code change, no restart. It
  defaults to UGX, so an existing deployment reads as it always did. The
  registry has the same setting as `RPCMS_CURRENCY_CODE`
  (scripts/generate_register_metadata.py), and the two should agree.

WHY THE CURRENCY IS NOT IN THE FIELD LABELS
  Odoo fixes a field's `string` when the class is defined, so a label cannot
  read a parameter. Rewriting labels in `fields_get` looks like the answer and
  is a trap: for a model extended with `_inherit`, the extended model comes
  first in the MRO, so a mixin's `fields_get` never runs and every label keeps
  the placeholder — which is exactly what happened here on 25 Nov 2026.

  So labels simply do not carry a currency: the field is "Commitment", not
  "Commitment (UGX)". The currency appears where it is actually needed —
  in the sentences, through `money()`, and once per group of amounts through
  the `rpcms_currency` field of `RpcmsMoneyFields` below.
"""

from odoo import fields, models

PARAM = "rpcms.currency_code"
DEFAULT = "UGX"


def currency_code(env) -> str:
    """The configured currency code, e.g. UGX, KES, ETB."""
    try:
        value = env["ir.config_parameter"].sudo().get_param(PARAM)
    except Exception:  # noqa: BLE001 - a missing parameter must never break a form
        value = None
    return (value or DEFAULT).strip() or DEFAULT


def money(env, amount, decimals: int = 0) -> str:
    """An amount as it should be read: "UGX 1,200,000"."""
    return f"{currency_code(env)} {amount or 0:,.{decimals}f}"


class RpcmsMoneyFields(models.AbstractModel):
    """Gives a model a read-only `rpcms_currency`, to show beside its amounts.

    Computed per record rather than stored: changing the parameter must change
    every screen at once, with nothing to migrate.
    """

    _name = "rpcms.money.fields"
    _description = "RPCMS currency shown beside amounts"

    rpcms_currency = fields.Char("Currency", compute="_compute_rpcms_currency",
                                 help="Every amount on this record is in this "
                                      "currency. Set it in Settings › Technical › "
                                      "System Parameters, key rpcms.currency_code.")

    def _compute_rpcms_currency(self):
        code = currency_code(self.env)
        for rec in self:
            rec.rpcms_currency = code
