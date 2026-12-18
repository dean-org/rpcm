"""The callback's checks, against a fake identity provider.

The provider is simulated by an RSA key of its own: the tests sign id_tokens
and user info with it (PS256, as eSignet 1.8 does) and serve its JWKS. Each test
breaks one thing a forged or replayed answer could get wrong.

Run: odoo --test-enable --stop-after-init -i g2p_beneficiary_authentication
"""

import json
import time
from datetime import timedelta
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit

import jwt
from cryptography.hazmat.primitives.asymmetric import rsa

from odoo import fields
from odoo.exceptions import UserError
from odoo.tests import TransactionCase, tagged

ISSUER = "http://idp.test"


class FakeResponse:
    def __init__(self, body, status=200, content_type="application/json"):
        self._body, self.status_code = body, status
        self.headers = {"content-type": content_type}
        self.text = body if isinstance(body, str) else json.dumps(body)

    def json(self):
        return self._body if not isinstance(self._body, str) else json.loads(self._body)

    def raise_for_status(self):
        if self.status_code >= 400:
            raise RuntimeError(self.status_code)


class FakeIdP:
    """Signs what a real provider would send, with whatever we want wrong."""

    def __init__(self):
        self.key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        self.kid = "idp-key-1"
        self.id_claims = {}
        self.userinfo = {}
        self.sign_with = None   # another key, to forge
        self.token_status = 200

    def jwks(self):
        jwk = json.loads(jwt.algorithms.RSAAlgorithm.to_jwk(self.key.public_key()))
        return {"keys": [{**jwk, "kid": self.kid, "use": "sig"}]}

    def sign(self, claims):
        return jwt.encode(claims, self.sign_with or self.key, algorithm="PS256",
                          headers={"kid": self.kid})

    def post(self, url, data=None, **_kw):
        assert url.endswith("/token")
        if self.token_status != 200:
            return FakeResponse({"error": "invalid_grant"}, self.token_status)
        return FakeResponse({"id_token": self.sign(self.id_claims), "access_token": "AT",
                             "token_type": "Bearer", "expires_in": 60})

    def get(self, url, **_kw):
        if url.endswith("/jwks.json"):
            return FakeResponse(self.jwks())
        if url.endswith("/userinfo"):
            return FakeResponse(self.sign(self.userinfo), content_type="application/jwt")
        raise AssertionError(url)


@tagged("post_install", "-at_install")
class TestBeneficiaryAuthentication(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.provider = cls.env["g2p.beneficiary.auth.provider"].create({
            "name": "Test IdP", "kind": "oidc", "issuer": ISSUER,
            "authorization_endpoint": ISSUER + "/authorize",
            "token_endpoint": ISSUER + "/token", "userinfo_endpoint": ISSUER + "/userinfo",
            "jwks_uri": ISSUER + "/jwks.json", "sequence": -100,
            "acr_values": "mosip:idp:acr:biometrics", "validity_minutes": 30})
        # Any record will do as "the thing handed over": a partner, made to
        # look like a beneficiary by patching the mixin's hooks onto it.
        cls.partner = cls.env["res.partner"].create({"name": "Beneficiary", "ref": "UGA-1"})

    def setUp(self):
        super().setUp()
        self.idp = FakeIdP()
        self.Tx = self.env["g2p.beneficiary.auth.transaction"]

    def start(self, subject="UGA-1"):
        tx, url = self.Tx._start(self.partner, self.provider, subject, "/web")
        q = {k: v[0] for k, v in parse_qs(urlsplit(url).query).items()}
        return tx, q

    def good(self, q, **over):
        now = int(time.time())
        self.idp.id_claims = {"iss": ISSUER, "aud": self.provider.client_id, "sub": "PSUT",
                              "nonce": q["nonce"], "iat": now, "exp": now + 300,
                              "acr": "mosip:idp:acr:biometrics", **over.pop("id", {})}
        self.idp.userinfo = {"sub": "PSUT", "individual_id": "UGA-1",
                             "auth_reference": "BIMS-AUTH-1", **over.pop("info", {})}

    def finish(self, tx, code="CODE"):
        with patch("odoo.addons.g2p_beneficiary_authentication.models.transaction.requests.post",
                   self.idp.post), \
             patch("odoo.addons.g2p_beneficiary_authentication.models.transaction.requests.get",
                   self.idp.get), \
             patch.object(type(self.partner), "_beneficiary_auth_succeeded",
                          lambda rec, t: None, create=True):
            return tx._finish(code=code)

    # ----------------------------------------------------------------- start
    def test_start_sends_pkce_nonce_acr_and_claims(self):
        tx, q = self.start()
        self.assertEqual(q["code_challenge_method"], "S256")
        self.assertEqual(q["acr_values"], "mosip:idp:acr:biometrics")
        self.assertIn("individual_id", json.loads(q["claims"])["userinfo"])
        self.assertEqual(tx.sudo().oauth_state, q["state"])
        self.assertTrue(self.provider.client_id.startswith("g2p-pbms-"))

    # ---------------------------------------------------------------- finish
    def test_the_right_person_is_authenticated(self):
        tx, q = self.start()
        self.good(q)
        tx = self.finish(tx)
        self.assertEqual(tx.state, "success", tx.failure_reason)
        self.assertEqual(tx.authenticated_subject, "UGA-1")
        self.assertEqual(tx.reference, "BIMS-AUTH-1")
        self.assertFalse(tx.sudo().nonce, "the OAuth secrets are cleared")

    def test_someone_else_is_refused(self):
        tx, q = self.start()
        self.good(q, info={"individual_id": "UGA-2"})
        tx = self.finish(tx)
        self.assertEqual(tx.state, "failed")
        self.assertIn("UGA-2", tx.failure_reason)

    def test_no_released_id_is_refused(self):
        tx, q = self.start()
        self.good(q)
        del self.idp.userinfo["individual_id"]
        self.assertEqual(self.finish(tx).state, "failed")

    def test_a_replayed_token_is_refused(self):
        tx, q = self.start()
        self.good(q, id={"nonce": "someone-elses-nonce"})
        self.assertIn("nonce", self.finish(tx).failure_reason)

    def test_a_weaker_method_is_refused(self):
        tx, q = self.start()
        self.good(q, id={"acr": "mosip:idp:acr:generated-code"})
        self.assertIn("generated-code", self.finish(tx).failure_reason)

    def test_a_token_for_another_client_is_refused(self):
        tx, q = self.start()
        self.good(q, id={"aud": "another-client"})
        self.assertEqual(self.finish(tx).state, "failed")

    def test_a_token_from_another_issuer_is_refused(self):
        tx, q = self.start()
        self.good(q, id={"iss": "http://evil.test"})
        self.assertEqual(self.finish(tx).state, "failed")

    def test_a_forged_signature_is_refused(self):
        tx, q = self.start()
        self.good(q)
        self.idp.sign_with = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        self.assertEqual(self.finish(tx).state, "failed")

    def test_userinfo_for_a_different_subject_is_refused(self):
        tx, q = self.start()
        self.good(q, info={"sub": "OTHER-PSUT"})
        self.assertIn("different person", self.finish(tx).failure_reason)

    def test_a_refused_code_fails_cleanly(self):
        tx, q = self.start()
        self.good(q)
        self.idp.token_status = 400
        self.assertIn("refused the code", self.finish(tx).failure_reason)

    def test_the_provider_reporting_an_error_fails(self):
        tx, _q = self.start()
        tx = tx._finish(error="access_denied", error_description="consent_rejected")
        self.assertEqual(tx.state, "failed")
        self.assertIn("consent_rejected", tx.failure_reason)

    def test_a_stale_attempt_is_not_found(self):
        tx, q = self.start()
        tx.sudo().started_at = fields.Datetime.now() - timedelta(hours=1)
        self.assertFalse(self.Tx._find_pending(q["state"]))
        self.assertEqual(tx.state, "failed")

    def test_an_unknown_state_is_not_found(self):
        self.assertFalse(self.Tx._find_pending("nobody-started-this"))

    # ------------------------------------------------------------------ keys
    def test_the_client_assertion_verifies_with_the_published_key(self):
        self.provider._ensure_key()
        token = self.provider._client_assertion("http://idp.test/token")
        pub = jwt.PyJWK(json.loads(self.provider.public_jwk), algorithm="RS256").key
        claims = jwt.decode(token, pub, algorithms=["RS256"], audience="http://idp.test/token")
        self.assertEqual(claims["iss"], self.provider.client_id)

    def test_a_new_key_is_a_new_client(self):
        self.provider._ensure_key()
        before = self.provider.client_id
        self.provider.action_generate_key()
        self.assertNotEqual(before, self.provider.client_id)

    def test_internal_url_rewrites_only_the_origin(self):
        self.provider.internal_base_url = "http://idp-internal:3000"
        self.assertEqual(self.provider._internal(ISSUER + "/v1/token"),
                         "http://idp-internal:3000/v1/token")
        self.assertEqual(self.provider._internal("http://elsewhere/x"), "http://elsewhere/x")

    def test_registration_lists_the_requested_claims(self):
        reg = self.provider.registration()
        self.assertEqual(reg["user_claims"], ["individual_id"])
        self.assertEqual(reg["acr_values"], ["mosip:idp:acr:biometrics"])

    def test_registration_shows_the_openg2p_logo(self):
        """eSignet's login page shows the client's logo. Odoo's default was
        shown until 18 Dec 2026; the module now carries the OpenG2P mark."""
        import os
        reg = self.provider.registration()
        path = "/g2p_beneficiary_authentication/static/src/img/client_logo.png"
        self.assertTrue(reg["logo_uri"].endswith(path), reg["logo_uri"])
        here = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        self.assertTrue(os.path.isfile(os.path.join(here, "static/src/img/client_logo.png")))

    def test_validity_must_be_positive(self):
        with self.assertRaises(Exception):
            with self.env.cr.savepoint():
                self.provider.validity_minutes = 0
                self.provider.flush_recordset()

    def test_a_model_must_say_which_id_to_prove(self):
        with self.assertRaises(NotImplementedError):
            self.env["g2p.beneficiary.auth.mixin"]._beneficiary_auth_subject()

    def test_no_provider_is_a_clear_error(self):
        self.env["g2p.beneficiary.auth.provider"].search([]).action_archive()
        with self.assertRaises(UserError):
            self.env["g2p.beneficiary.auth.mixin"]._beneficiary_auth_provider()
