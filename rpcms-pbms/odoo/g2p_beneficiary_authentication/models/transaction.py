"""One attempt to authenticate one beneficiary, and its outcome.

start  -> the browser goes to the provider with state, nonce and a PKCE challenge
finish -> the provider sends the browser back with a code; this server swaps
          it for tokens (private_key_jwt), verifies the id_token and the user
          info against the provider's keys, and compares the authenticated ID
          with the one the record expects.

KEPT: who started it, when, for which record, the outcome, the authenticated
ID, the provider's reference and the method (acr). NOT KEPT: the tokens and any
other claim - this is authentication, not a profile lookup.
"""

import base64
import hashlib
import json
import logging
import secrets
from datetime import timedelta
from urllib.parse import urlencode

import requests

from odoo import _, api, fields, models
from odoo.exceptions import UserError

from .provider import TIMEOUT, b64u

_logger = logging.getLogger(__name__)

# How long the officer has, from pressing Authenticate, to finish on the
# provider's page.
PENDING_MINUTES = 15


class AuthFailed(Exception):
    """The person was not authenticated as the beneficiary. Shown to the officer."""


class G2PBeneficiaryAuthTransaction(models.Model):
    _name = "g2p.beneficiary.auth.transaction"
    _description = "Beneficiary authentication"
    _order = "id desc"
    _rec_name = "expected_subject"

    provider_id = fields.Many2one("g2p.beneficiary.auth.provider", required=True,
                                  ondelete="restrict", readonly=True)
    res_model = fields.Char("Record type", required=True, readonly=True, index=True)
    res_id = fields.Integer("Record", required=True, readonly=True, index=True)
    record_name = fields.Char(readonly=True)
    expected_subject = fields.Char("Beneficiary ID", required=True, readonly=True)
    user_id = fields.Many2one("res.users", "Started by", required=True, readonly=True,
                              default=lambda self: self.env.user)
    state = fields.Selection([("pending", "Waiting for the provider"),
                              ("success", "Authenticated"), ("failed", "Failed")],
                             default="pending", required=True, readonly=True, index=True)
    started_at = fields.Datetime(default=fields.Datetime.now, readonly=True)
    completed_at = fields.Datetime(readonly=True)
    authenticated_subject = fields.Char("Authenticated ID", readonly=True)
    reference = fields.Char(readonly=True, help="The identity provider's reference")
    acr = fields.Char("Method (acr)", readonly=True)
    failure_reason = fields.Char(readonly=True)
    return_url = fields.Char(readonly=True)
    used = fields.Boolean(readonly=True, help="Already used for a handover")

    # The OAuth secrets of a pending attempt. Cleared once it completes.
    oauth_state = fields.Char(readonly=True, index=True, copy=False, groups="base.group_system")
    nonce = fields.Char(readonly=True, copy=False, groups="base.group_system")
    code_verifier = fields.Char(readonly=True, copy=False, groups="base.group_system")

    # ------------------------------------------------------------------ start
    @api.model
    def _start(self, record, provider, subject, return_url):
        """Create the attempt; return the provider URL to send the browser to."""
        provider._ensure_key()
        ep = provider._endpoints()
        state, nonce = secrets.token_urlsafe(24), secrets.token_urlsafe(24)
        verifier = b64u(secrets.token_bytes(48))
        tx = self.sudo().create({
            "provider_id": provider.id, "res_model": record._name, "res_id": record.id,
            "record_name": record.display_name, "expected_subject": subject,
            "user_id": self.env.user.id, "return_url": return_url,
            "oauth_state": state, "nonce": nonce, "code_verifier": verifier})
        params = {
            "client_id": provider.client_id, "response_type": "code",
            "redirect_uri": provider._redirect_uri(), "scope": provider.scope,
            "state": state, "nonce": nonce,
            "code_challenge": b64u(hashlib.sha256(verifier.encode()).digest()),
            "code_challenge_method": "S256",
            "claims": json.dumps(provider._requested_claims(), separators=(",", ":")),
        }
        if provider.acr_values:
            params["acr_values"] = provider.acr_values
        if provider.prompt:
            params["prompt"] = provider.prompt
        if provider.ui_locales:
            params["ui_locales"] = provider.ui_locales
            params["claims_locales"] = provider.ui_locales.split()[0]
        _logger.info("beneficiary auth %s started for %s,%s (%s)", tx.id, record._name,
                     record.id, subject)
        return tx, f"{ep['authorization']}?{urlencode(params)}"

    # ----------------------------------------------------------------- finish
    @api.model
    def _find_pending(self, state):
        tx = self.sudo().search([("oauth_state", "=", state), ("state", "=", "pending")], limit=1)
        if not tx:
            return tx
        if tx.started_at < fields.Datetime.now() - timedelta(minutes=PENDING_MINUTES):
            tx._fail(_("The authentication took longer than %s minutes. Start again.",
                       PENDING_MINUTES))
            return self.browse()
        return tx

    def _fail(self, reason):
        self.ensure_one()
        self.sudo().write({"state": "failed", "failure_reason": reason[:500],
                           "completed_at": fields.Datetime.now(),
                           "oauth_state": False, "nonce": False, "code_verifier": False})
        _logger.info("beneficiary auth %s failed: %s", self.id, reason)

    def _finish(self, code=None, error=None, error_description=None):
        """Complete a pending attempt. Never raises: the outcome is on the record."""
        self.ensure_one()
        tx = self.sudo()
        if error:
            tx._fail(_("The provider did not authenticate the person (%(err)s%(desc)s).",
                       err=error, desc=f": {error_description}" if error_description else ""))
            return tx
        try:
            claims = tx._exchange(code)
            tx._bind(claims)
        except AuthFailed as exc:
            tx._fail(str(exc))
        except (requests.RequestException, UserError) as exc:
            tx._fail(_("Could not complete with the provider: %s", exc))
        except Exception as exc:  # noqa: BLE001 - a bad token must fail the attempt, not the page
            _logger.exception("beneficiary auth %s", tx.id)
            tx._fail(_("The provider's answer could not be verified (%s).", type(exc).__name__))
        return tx

    def _exchange(self, code):
        """Code -> tokens -> verified claims (id_token + user info)."""
        import jwt  # PyJWT

        p = self.provider_id
        ep = p._endpoints()
        if not code:
            raise AuthFailed(_("The provider sent no authorisation code."))
        resp = requests.post(p._internal(ep["token"]), timeout=TIMEOUT, data={
            "grant_type": "authorization_code", "code": code,
            "redirect_uri": p._redirect_uri(), "client_id": p.client_id,
            "code_verifier": self.code_verifier,
            "client_assertion_type": "urn:ietf:params:oauth:client-assertion-type:jwt-bearer",
            "client_assertion": p._client_assertion(ep["token"]),
        })
        try:
            tokens = resp.json()
        except ValueError:
            tokens = {}
        if resp.status_code != 200 or "id_token" not in tokens:
            raise AuthFailed(_("The provider refused the code (%s).",
                               tokens.get("error_description") or tokens.get("error")
                               or resp.status_code))

        jwks = requests.get(p._internal(ep["jwks"]), timeout=TIMEOUT).json()

        def key_for(token):
            head = jwt.get_unverified_header(token)
            for k in jwks.get("keys", []):
                if k.get("kid") == head.get("kid"):
                    return jwt.PyJWK(k, algorithm=head.get("alg")).key, head.get("alg")
            raise AuthFailed(_("The token is signed with a key the provider does not publish."))

        key, alg = key_for(tokens["id_token"])
        id_claims = jwt.decode(tokens["id_token"], key=key, algorithms=[alg],
                               audience=p.client_id, issuer=p.issuer.rstrip("/"), leeway=60)
        if id_claims.get("nonce") != self.nonce:
            raise AuthFailed(_("The id_token is not for this attempt (nonce)."))
        wanted = (p.acr_values or "").split()
        if wanted and id_claims.get("acr") not in wanted:
            raise AuthFailed(_("The person was authenticated by %(got)s, not %(want)s.",
                               got=id_claims.get("acr") or _("an unknown method"),
                               want=" / ".join(wanted)))

        info = {}
        if tokens.get("access_token"):
            r = requests.get(p._internal(ep["userinfo"]), timeout=TIMEOUT,
                             headers={"Authorization": f"Bearer {tokens['access_token']}"})
            r.raise_for_status()
            if r.headers.get("content-type", "").startswith("application/json"):
                info = r.json()
            else:  # a signed (JWS) user info
                ukey, ualg = key_for(r.text.strip())
                info = jwt.decode(r.text.strip(), key=ukey, algorithms=[ualg],
                                  options={"verify_aud": False}, leeway=60)
            if info.get("sub") and info["sub"] != id_claims.get("sub"):
                raise AuthFailed(_("The user info is for a different person than the id_token."))
        return {**id_claims, **info}

    def _bind(self, claims):
        """The authenticated person must be the beneficiary."""
        p = self.provider_id
        got = claims.get(p.subject_claim)
        if not got:
            raise AuthFailed(_("The provider did not release %s - did the person decline "
                               "consent?", p.subject_claim))
        got = str(got).strip()
        if got != self.expected_subject.strip():
            raise AuthFailed(_("Authenticated as %(got)s, but this is %(want)s's entitlement.",
                               got=got, want=self.expected_subject))
        self.write({"state": "success", "completed_at": fields.Datetime.now(),
                    "authenticated_subject": got,
                    "reference": str(claims.get(p.reference_claim) or "")[:120]
                    or base64.b32encode(hashlib.sha256(json.dumps(
                        claims, sort_keys=True, default=str).encode()).digest())[:16].decode(),
                    "acr": claims.get("acr"),
                    "oauth_state": False, "nonce": False, "code_verifier": False})
        record = self.env[self.res_model].browse(self.res_id).exists()
        if record:
            record._beneficiary_auth_succeeded(self)
        _logger.info("beneficiary auth %s succeeded: %s (%s)", self.id, got, self.reference)

    # ------------------------------------------------------------------ views
    def action_open_record(self):
        self.ensure_one()
        return {"type": "ir.actions.act_window", "res_model": self.res_model,
                "res_id": self.res_id, "view_mode": "form"}

    @api.model
    def _gc_pending(self):
        old = self.sudo().search([("state", "=", "pending"), ("started_at", "<",
                                  fields.Datetime.now() - timedelta(minutes=PENDING_MINUTES))])
        for tx in old:
            tx._fail(_("Abandoned: never came back from the provider."))
