"""Inherit this on any model that hands something to a person.

    class MyEntitlement(models.Model):
        _inherit = ["g2p.beneficiary.auth.mixin"]

        def _beneficiary_auth_subject(self):
            return self.beneficiary_national_id      # what the person must prove

Then a button calling `action_beneficiary_authenticate` sends the officer's
browser to the identity provider, and on success the record gets
`beneficiary_authenticated_at`, `beneficiary_auth_reference` and
`beneficiary_auth_fresh` (still within the provider's validity).

Hooks to override:
  _beneficiary_auth_subject()     REQUIRED: the ID the person must prove
  _beneficiary_auth_check()       raise UserError if it may not start now
  _beneficiary_auth_provider()    which provider (default: the first active)
  _beneficiary_auth_return_url()  where the browser lands afterwards
  _beneficiary_auth_succeeded(tx) called on success (call super)
"""

from datetime import timedelta

from odoo import _, api, fields, models
from odoo.exceptions import UserError


class G2PBeneficiaryAuthMixin(models.AbstractModel):
    _name = "g2p.beneficiary.auth.mixin"
    _description = "Beneficiary authentication (mixin)"

    beneficiary_auth_transaction_id = fields.Many2one(
        "g2p.beneficiary.auth.transaction", "Last authentication", readonly=True, copy=False)
    beneficiary_authenticated_at = fields.Datetime("Authenticated at", readonly=True, copy=False)
    beneficiary_auth_reference = fields.Char("Authentication reference", readonly=True,
                                             copy=False)
    beneficiary_auth_fresh = fields.Boolean("Authentication valid",
                                            compute="_compute_beneficiary_auth_fresh")
    beneficiary_auth_expires_at = fields.Datetime("Authentication valid until",
                                                  compute="_compute_beneficiary_auth_fresh")

    @api.depends("beneficiary_authenticated_at", "beneficiary_auth_transaction_id")
    def _compute_beneficiary_auth_fresh(self):
        now = fields.Datetime.now()
        for rec in self:
            tx = rec.beneficiary_auth_transaction_id
            if rec.beneficiary_authenticated_at and tx and not tx.used:
                until = rec.beneficiary_authenticated_at + timedelta(
                    minutes=tx.provider_id.validity_minutes)
                rec.beneficiary_auth_expires_at = until
                rec.beneficiary_auth_fresh = now <= until
            else:
                rec.beneficiary_auth_expires_at = False
                rec.beneficiary_auth_fresh = False

    # ------------------------------------------------------------------ hooks
    def _beneficiary_auth_subject(self):
        raise NotImplementedError(f"{self._name} must say which ID the person must prove")

    def _beneficiary_auth_check(self):
        """Raise UserError if this record may not be authenticated now."""

    def _beneficiary_auth_provider(self):
        provider = self.env["g2p.beneficiary.auth.provider"].sudo().search([], limit=1)
        if not provider:
            raise UserError(_("No authentication provider is set up. Add one under "
                              "Beneficiary authentication > Providers."))
        return provider

    def _beneficiary_auth_return_url(self):
        return f"/web#id={self.id}&model={self._name}&view_type=form"

    def _beneficiary_auth_succeeded(self, tx):
        self.sudo().write({"beneficiary_auth_transaction_id": tx.id,
                           "beneficiary_authenticated_at": tx.completed_at,
                           "beneficiary_auth_reference": tx.reference})

    def _beneficiary_auth_consume(self):
        """Mark the authentication as used (e.g. by a handover). One
        authentication, one use."""
        for rec in self:
            if not rec.beneficiary_auth_fresh:
                raise UserError(_("%s has no valid authentication. Authenticate first.",
                                  rec.display_name))
            rec.beneficiary_auth_transaction_id.sudo().used = True

    # ----------------------------------------------------------------- action
    def action_beneficiary_authenticate(self):
        self.ensure_one()
        self._beneficiary_auth_check()
        subject = self._beneficiary_auth_subject()
        if not subject:
            raise UserError(_("%s has no ID to authenticate against.", self.display_name))
        _tx, url = self.env["g2p.beneficiary.auth.transaction"]._start(
            self, self._beneficiary_auth_provider(), subject, self._beneficiary_auth_return_url())
        return {"type": "ir.actions.act_url", "url": url, "target": "self"}
