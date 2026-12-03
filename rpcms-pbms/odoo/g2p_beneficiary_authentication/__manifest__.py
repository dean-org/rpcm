# ruff: noqa: B018
{
    "name": "G2P Beneficiary Authentication (OIDC / eSignet)",
    "version": "17.0.1.0.0",
    "summary": "Authenticate a beneficiary in person - fingerprint or face through "
               "MOSIP eSignet, or any OpenID Connect provider - before a benefit "
               "is handed over",
    "description": """
A reusable building block, with nothing programme-specific in it.

* **Providers**: an OpenID Connect identity provider (MOSIP eSignet by default):
  issuer, endpoints (or discovery), client id and key (private_key_jwt, generated
  here), scope, ACR (e.g. biometrics only), claims to request, which claim
  must equal the beneficiary's ID, and how long an authentication stays valid.
  On eSignet's development profile the client can be registered from here.
* **Mixin** ``g2p.beneficiary.auth.mixin``: inherit it on any model that
  hands something to a person, say which ID the person must prove
  (``_beneficiary_auth_subject``), and the model gets an "Authenticate"
  action, the last authentication and whether it is still fresh.
* **Log**: every attempt, who started it, the outcome and the identity
  provider's reference. No id_token and no user profile is kept: only the
  authenticated ID, the reference and the time.

The browser goes to the provider's login page (eSignet: biometric capture via
the officer's SBI device) and comes back to ``/g2p_beneficiary_auth/callback``,
where the code is exchanged server-to-server, the id_token and user info are
verified against the provider's keys, and the authenticated ID is compared
with the one the record expects.
""",
    "category": "G2P",
    "license": "LGPL-3",
    "depends": ["base", "web"],
    "external_dependencies": {"python": ["jwt", "cryptography", "requests"]},
    "data": [
        "security/ir.model.access.csv",
        "views/provider_views.xml",
        "views/transaction_views.xml",
    ],
    "installable": True,
    "application": False,
    "auto_install": False,
}
