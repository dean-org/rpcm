"""An OpenID Connect identity provider used to authenticate beneficiaries.

Built for MOSIP eSignet (biometric login through an SBI device) but nothing
here is eSignet-only except `action_register_client`, which uses eSignet's
client-management API.

TWO ORIGINS
  The browser reaches the provider at its public URL (the issuer, e.g.
  http://localhost:18110). Odoo, inside Docker, may not: `internal_base_url`
  (e.g. http://refugee-esignet-ui:3000) replaces the issuer's origin for every
  server-to-server call. Tokens are still checked against the PUBLIC issuer,
  and the client assertion's audience is the PUBLIC token endpoint, because
  that is what the provider knows itself as.
"""

import base64
import hashlib
import json
import logging
import secrets
from datetime import datetime, timezone

import requests
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa

from odoo import _, api, fields, models
from odoo.exceptions import UserError

_logger = logging.getLogger(__name__)

TIMEOUT = 20
CALLBACK_PATH = "/g2p_beneficiary_auth/callback"
# The OpenG2P mark, shipped with this module so it does not depend on a theme.
CLIENT_LOGO = "/g2p_beneficiary_authentication/static/src/img/client_logo.png"


def b64u(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).decode().rstrip("=")


class G2PBeneficiaryAuthProvider(models.Model):
    _name = "g2p.beneficiary.auth.provider"
    _description = "Beneficiary authentication provider (OIDC)"
    _order = "sequence, id"

    name = fields.Char(required=True)
    active = fields.Boolean(default=True)
    sequence = fields.Integer(default=10)
    kind = fields.Selection([("esignet", "MOSIP eSignet"), ("oidc", "Other OpenID Connect")],
                            default="esignet", required=True)

    # --- where it is -------------------------------------------------------
    issuer = fields.Char(required=True, help="The provider's public URL and issuer, as the "
                         "officer's browser reaches it, e.g. http://localhost:18110")
    internal_base_url = fields.Char(
        "Internal base URL",
        help="How this server reaches the provider, if not by the public URL, e.g. "
             "http://refugee-esignet-ui:3000. Replaces the issuer's origin in "
             "server-to-server calls only.")
    authorization_endpoint = fields.Char(help="Empty: read from the provider's discovery document.")
    token_endpoint = fields.Char()
    userinfo_endpoint = fields.Char()
    jwks_uri = fields.Char("JWKS URI")

    # --- who we are --------------------------------------------------------
    client_id = fields.Char("Client ID", copy=False,
                            help="Empty: derived from the key (client_id_prefix + key "
                                 "thumbprint) when the key is generated.")
    client_id_prefix = fields.Char(default="g2p-pbms")
    client_name = fields.Char(default="PBMS", help="How the provider's page names this "
                              "system to the person: \"<client name> is requesting...\"")
    relying_party_id = fields.Char(default="g2p", help="eSignet: the relying party the client "
                                   "belongs to. The identity system may scope its "
                                   "pseudonymous subject (sub) to it.")
    private_key = fields.Text(copy=False, groups="base.group_system",
                              help="PEM. Generated here; never leaves this server.")
    key_id = fields.Char(copy=False, readonly=True)
    public_jwk = fields.Text("Public key (JWK)", compute="_compute_public_jwk",
                             help="Register this with the provider.")
    redirect_uri = fields.Char(
        help="Where the provider sends the browser back. Empty: this server's "
             f"web.base.url + {CALLBACK_PATH}.")

    # --- what we ask for ---------------------------------------------------
    scope = fields.Char(default="openid", required=True)
    acr_values = fields.Char(
        "ACR values", default="mosip:idp:acr:biometrics",
        help="Space-separated. The id_token's acr must be one of them, so an "
             "officer cannot complete with a weaker method than asked for.")
    claims = fields.Text(default=json.dumps({"userinfo": {"individual_id": {"essential": True}},
                                             "id_token": {}}),
                         help="The OIDC claims request (JSON).")
    subject_claim = fields.Char(
        default="individual_id", required=True,
        help="The claim (id_token or user info) that must equal the beneficiary's "
             "ID. eSignet: individual_id, released only if the person consents "
             "on the eSignet page; `sub` is a pseudonym.")
    reference_claim = fields.Char(default="auth_reference",
                                  help="A claim holding the identity system's own "
                                       "reference for this authentication, if any.")
    prompt = fields.Selection([("login", "Always authenticate (login)"),
                               ("consent", "Always ask consent too (consent)"),
                               ("", "Provider decides")], default="login")
    ui_locales = fields.Char(default="en")
    validity_minutes = fields.Integer(
        default=30, required=True,
        help="How long a successful authentication may be used for, e.g. to "
             "hand the benefit over. After that, authenticate again.")

    _sql_constraints = [("validity_positive", "check(validity_minutes > 0)",
                         "The validity must be at least one minute.")]

    # ----------------------------------------------------------------- URLs
    def _origin(self, url):
        parts = url.split("/", 3)
        return "/".join(parts[:3])

    def _internal(self, url):
        """The URL this server should call for a public provider URL."""
        self.ensure_one()
        if not self.internal_base_url:
            return url
        public = self._origin(self.issuer.rstrip("/"))
        if url.startswith(public):
            return self.internal_base_url.rstrip("/") + url[len(public):]
        return url

    def _redirect_uri(self):
        self.ensure_one()
        if self.redirect_uri:
            return self.redirect_uri
        base = self.env["ir.config_parameter"].sudo().get_param("web.base.url", "")
        return base.rstrip("/") + CALLBACK_PATH

    def _discover(self):
        self.ensure_one()
        url = self._internal(self.issuer.rstrip("/") + "/.well-known/openid-configuration")
        try:
            resp = requests.get(url, timeout=TIMEOUT)
            resp.raise_for_status()
            return resp.json()
        except Exception as exc:
            raise UserError(_("Cannot reach %(name)s at %(url)s: %(err)s",
                              name=self.name, url=url, err=exc)) from exc

    def _endpoints(self):
        """{authorization, token, userinfo, jwks} - public URLs."""
        self.ensure_one()
        need = not (self.authorization_endpoint and self.token_endpoint
                    and self.userinfo_endpoint and self.jwks_uri)
        doc = self._discover() if need else {}
        out = {
            "authorization": self.authorization_endpoint or doc.get("authorization_endpoint"),
            "token": self.token_endpoint or doc.get("token_endpoint"),
            "userinfo": self.userinfo_endpoint or doc.get("userinfo_endpoint"),
            "jwks": self.jwks_uri or doc.get("jwks_uri"),
        }
        missing = [k for k, v in out.items() if not v]
        if missing:
            raise UserError(_("%(name)s does not say where its %(what)s endpoint is.",
                              name=self.name, what=", ".join(missing)))
        return out

    def action_fetch_endpoints(self):
        for rec in self:
            doc = rec._discover()
            rec.write({"authorization_endpoint": doc.get("authorization_endpoint"),
                       "token_endpoint": doc.get("token_endpoint"),
                       "userinfo_endpoint": doc.get("userinfo_endpoint"),
                       "jwks_uri": doc.get("jwks_uri")})
        return True

    # ------------------------------------------------------------------ key
    def _private_key(self):
        self.ensure_one()
        pem = self.sudo().private_key
        if not pem:
            raise UserError(_("%s has no key yet: generate one first.", self.name))
        return serialization.load_pem_private_key(pem.encode(), password=None)

    @api.depends("key_id")
    def _compute_public_jwk(self):
        for rec in self:
            pem = rec.sudo().private_key
            rec.public_jwk = json.dumps(rec._jwk(pem), indent=2) if pem else False

    def _jwk(self, pem):
        key = serialization.load_pem_private_key(pem.encode(), password=None)
        nums = key.public_key().public_numbers()
        n = nums.n.to_bytes((nums.n.bit_length() + 7) // 8, "big")
        e = nums.e.to_bytes((nums.e.bit_length() + 7) // 8, "big")
        jwk = {"kty": "RSA", "e": b64u(e), "n": b64u(n)}
        # RFC 7638 thumbprint: the key's stable name.
        thumb = b64u(hashlib.sha256(json.dumps(jwk, separators=(",", ":"),
                                               sort_keys=True).encode()).digest())
        return {**jwk, "kid": thumb, "alg": "RS256", "use": "sig"}

    def action_generate_key(self):
        """A new RSA-2048 key. A client id derived from the old key changes too,
        so the provider sees a NEW client: register it again."""
        for rec in self:
            key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
            pem = key.private_bytes(serialization.Encoding.PEM,
                                    serialization.PrivateFormat.PKCS8,
                                    serialization.NoEncryption()).decode()
            kid = rec._jwk(pem)["kid"]
            vals = {"private_key": pem, "key_id": kid}
            if not rec.client_id or rec.client_id.startswith(f"{rec.client_id_prefix}-"):
                vals["client_id"] = f"{rec.client_id_prefix}-{kid[:12]}"
            rec.sudo().write(vals)
        return True

    def _ensure_key(self):
        self.ensure_one()
        if not self.sudo().private_key:
            self.action_generate_key()

    def _client_assertion(self, audience):
        """private_key_jwt: a short-lived JWT signed with our key."""
        import jwt  # PyJWT; imported here so a missing library names this addon

        self.ensure_one()
        now = int(datetime.now(timezone.utc).timestamp())
        return jwt.encode({"iss": self.client_id, "sub": self.client_id, "aud": audience,
                           "jti": secrets.token_urlsafe(16), "iat": now, "exp": now + 120},
                          self._private_key(), algorithm="RS256",
                          headers={"kid": self.key_id})

    # ---------------------------------------------------- client registration
    def _requested_claims(self):
        self.ensure_one()
        try:
            return json.loads(self.claims or "{}")
        except ValueError as exc:
            raise UserError(_("Claims on %s is not valid JSON.", self.name)) from exc

    def registration(self):
        """What the provider needs to know about this client (generates the key
        if there is none). Also what an administrator registers by hand."""
        self.ensure_one()
        self._ensure_key()
        claims = self._requested_claims()
        user_claims = sorted(set(claims.get("userinfo", {})) | set(claims.get("id_token", {})))
        return {"client_id": self.client_id, "public_jwk": json.loads(self.public_jwk),
                "redirect_uri": self._redirect_uri(), "relying_party_id": self.relying_party_id,
                "user_claims": user_claims, "acr_values": (self.acr_values or "").split(),
                # Shown on eSignet's login page beside eSignet's own logo.
                "logo_uri": self._redirect_uri().split(CALLBACK_PATH)[0] + CLIENT_LOGO}

    def action_register_client(self):
        """Register (or update) this client in eSignet through its
        client-management API. That API is open only on eSignet's development
        profile; a production eSignet onboards clients through MOSIP's partner
        management instead - give it `registration()`."""
        self.ensure_one()
        if self.kind != "esignet":
            raise UserError(_("Only an eSignet client can be registered from here."))
        reg = self.registration()
        api = self._internal(self._origin(self.issuer.rstrip("/")) + "/v1/esignet")
        session = requests.Session()

        def csrf():
            # Spring Security 6: the MASKED token from the body, with the cookie.
            r = session.get(api + "/csrf/token", timeout=TIMEOUT)
            r.raise_for_status()
            body = r.json()
            return {body["headerName"]: body["token"]}

        now = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%f")[:-3] + "Z"
        common = {"clientName": self.client_name or self.name, "redirectUris": [reg["redirect_uri"]],
                  "userClaims": reg["user_claims"], "authContextRefs": reg["acr_values"],
                  "logoUri": reg["logo_uri"],
                  "grantTypes": ["authorization_code"], "clientAuthMethods": ["private_key_jwt"],
                  "additionalConfig": {"userinfo_response_type": "JWS",
                                       "purpose": {"type": "verify"},
                                       "signup_banner_required": False,
                                       "forgot_pwd_link_required": False,
                                       "consent_expire_in_mins": 525600}}
        try:
            r = session.post(api + "/client-mgmt/client", headers=csrf(), timeout=TIMEOUT, json={
                "requestTime": now, "request": {**common, "clientId": reg["client_id"],
                                                "publicKey": reg["public_jwk"],
                                                "relyingPartyId": reg["relying_party_id"]}})
            errors = r.json().get("errors") or []
            if errors and errors[0].get("errorCode") == "duplicate_client_id":
                r = session.put(f"{api}/client-mgmt/client/{reg['client_id']}", headers=csrf(),
                                timeout=TIMEOUT, json={"requestTime": now, "request": {
                                    **common, "status": "ACTIVE"}})
                errors = r.json().get("errors") or []
        except requests.RequestException as exc:
            raise UserError(_("Cannot reach eSignet at %(url)s: %(err)s", url=api, err=exc)) from exc
        if errors:
            raise UserError(_("eSignet refused the client: %s", errors))
        _logger.info("eSignet client %s registered at %s", reg["client_id"], api)
        return reg["client_id"]
