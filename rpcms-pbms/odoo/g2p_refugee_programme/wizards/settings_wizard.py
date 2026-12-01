"""The RPCMS settings screen — currently one setting: the currency.

WHY THIS SCREEN EXISTS (25 Nov 2026)
  The currency lives in `ir.config_parameter` (`rpcms.currency_code`), which is
  the right place for it: one value, read by every screen, changed without a
  code change or a restart. But Odoo only shows `ir.config_parameter` under
  Settings › Technical › System Parameters, and that whole menu is HIDDEN
  unless developer mode is switched on. So the setting was configurable and
  effectively unreachable at the same time - it was reported as "I'm unable to
  change the currency", which was fair.

  This gives it a menu item of its own, under PBMS › Master Data, that an
  administrator can open and save without knowing what a system parameter is.
  It writes the same parameter, so a deployment that sets the parameter
  directly (Helm, a SQL seed, an existing dev-mode habit) keeps working.

WHAT CHANGING IT DOES, AND DOES NOT DO
  It changes how amounts READ. It converts nothing: there is one currency in a
  deployment and the figures already stored are in it. Changing UGX to KES does
  not rescale 1,200,000,000 - it says the same number is Kenyan shillings. That
  is the honest behaviour for a system that records assistance and makes no
  payments, and the form says so on screen rather than leaving an administrator
  to assume a conversion happened.

  It also does not reach the registry: the registry bakes the code into its
  intake-form labels when its metadata is generated (RPCMS_CURRENCY_CODE in
  scripts/generate_register_metadata.py). The form says that too, because the
  two drifting apart is the one way to get this wrong.
"""

from odoo import api, fields, models
from odoo.exceptions import UserError

from ..models.currency import DEFAULT, PARAM, money
from ..models.program import _notify

# A code is short and has no spaces. Beyond that this does not police the
# value: ISO 4217 is three letters, but a deployment may legitimately want a
# symbol or a local abbreviation, and refusing one would be this screen
# inventing a rule nobody asked for.
MAX_LEN = 8


class RpcmsSettings(models.TransientModel):
    _name = "rpcms.settings"
    _description = "RPCMS settings"

    currency_code = fields.Char(
        "Currency code", required=True, size=MAX_LEN,
        help="How amounts are labelled across RPCMS, e.g. UGX, KES, ETB. "
             "Stored as the system parameter rpcms.currency_code.")
    preview = fields.Char("Amounts will read", compute="_compute_preview",
                          help="A sample amount, shown the way every RPCMS screen will "
                               "show it once this is saved.")

    @api.model
    def default_get(self, fields_list):
        values = super().default_get(fields_list)
        values["currency_code"] = self.env["ir.config_parameter"].sudo().get_param(
            PARAM) or DEFAULT
        return values

    @api.depends("currency_code")
    def _compute_preview(self):
        """Show the sample with the TYPED code, not the saved one.

        The point of the preview is to answer "what will this look like" before
        committing to it, so it cannot go through `money()`, which reads the
        parameter as it currently stands.
        """
        for rec in self:
            code = (rec.currency_code or "").strip() or DEFAULT
            rec.preview = f"{code} 1,200,000"

    def action_save(self):
        self.ensure_one()
        code = (self.currency_code or "").strip()
        if not code:
            raise UserError("Give a currency code, for example UGX. "
                            "RPCMS cannot show amounts with no currency at all.")
        if " " in code:
            raise UserError(f"'{code}' has a space in it. A currency code is one "
                            "word, for example UGX or KES.")
        self.env["ir.config_parameter"].sudo().set_param(PARAM, code)
        # Read it back through the normal path, so the toast proves the change
        # took effect rather than repeating what was typed.
        return _notify(
            f"Currency saved. Amounts now read {money(self.env, 1200000)}. "
            f"The registry's own intake-form labels are set separately, when its "
            f"metadata is generated (RPCMS_CURRENCY_CODE) - set it to {code} there too.",
            "success")
