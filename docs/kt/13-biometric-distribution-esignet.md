# 13 — Biometric authentication at distribution (eSignet)

> Branch `abhay_develop`, 3 December 2026. Read [06 PBMS](06-pbms.md) and
> [10 Mocks](10-mocks.md) first.

## What it does

A refugee whose household is entitled in an **active cycle** comes to the
office. On the cycle in PBMS the officer:

1. presses **Authenticate** on the household's row. The browser goes to the
   **eSignet** login page;
2. types the household's ProGres ID there and presses **Scan and Verify**. The
   fingerprint scanner (or face camera) captures the person, eSignet asks the
   identity system (**UNHCR BIMS**, mocked) whether it matches that ID, and the
   refugee allows the ID to be shared;
3. lands back on the cycle. The row now says **Authenticated**, valid for 30
   minutes, with the identity system's reference (`BIMS-AUTH-…`);
4. hands the assistance over and presses **Record handover**. The row says
   **Collected**, with who, when and the authentication reference.

| Status | Meaning | Buttons |
|---|---|---|
| Not authenticated | entitled, nobody has proved to be this household yet | Authenticate |
| Authenticated | biometric match within the last 30 min, not yet used | Record handover |
| Authentication expired | matched, but too long ago | Authenticate |
| Collected | handed over; final | — |
| Superseded | a later assignment no longer lists the household | — |

The cycle shows **Authenticated now**, **Collected** and **Collected value**.
RPCMS records the handover. It pays nothing.

## The pieces

```
 PBMS (Odoo :18069)                             eSignet 1.8.0 (REAL, unmodified)
 ┌──────────────────────────────┐  authorize   ┌────────────────────────────────┐
 │ g2p_refugee_programme        │ ───────────▶ │ oidc-ui :18110  (login page)   │
 │   entitlement = mixin user   │              │   └─SBI─▶ MOCK scanner         │
 │ g2p_beneficiary_authentication│ ◀── code ── │           127.0.0.1:4501       │
 │   provider · log · callback  │  token/userinfo (server to server)            │
 │   verify PS256, bind ID      │ ───────────▶ │ esignet :8088                  │
 └──────────────────────────────┘              │   esignet-mock-plugin 1.4.0    │
                                               │     └─REST─▶ MOCK BIMS (:18112)│
                                               └────────────────────────────────┘
```

| Piece | Where | Real or mock |
|---|---|---|
| eSignet service + login page | `mosipid/esignet-with-plugins:1.8.0`, `mosipid/oidc-ui:1.8.0`, in `refugee-registry/docker-compose.esignet.yaml` | **REAL** |
| eSignet's authenticator plugin | `esignet-mock-plugin.jar` (inside that image) | real MOSIP code, pointed at our BIMS |
| Identity system (biometric match) | `refugee-registry/mocks/refugee_mocks/bims.py` (`MOCK_SERVICE=bims`) | **MOCK** UNHCR BIMS |
| Biometric device service (SBI 0.9.5) | `refugee-registry/mocks/refugee_mocks/sbi.py` (`MOCK_SERVICE=sbi`) | **MOCK** scanner |
| Biometric enrolments | `refugee-registry/mocks/data/bims_biometrics.json`, written by `scripts/make_mock_biometrics.py` | **FICTIONAL** |
| OIDC client, log, callback, mixin | `rpcms-pbms/odoo/g2p_beneficiary_authentication/` | ours, generic |
| Statuses, buttons, handover | `rpcms-pbms/odoo/g2p_refugee_programme/` (`models/result.py`, `views/result_view.xml`) | ours, RPCMS |

### Why PBMS and not the registry

The registry has an upstream "registrant authentication" flow
(`g2p_registrant_authentication_service.py`). It is built for long-lived KYC
re-verification: 730-day validity, it stores the user's claims and it raises
change requests from them. A handover needs a minutes-long proof, tied to one
entitlement, on the screen where the officer works. That screen is the PBMS
cycle. PBMS only reads the registry, so the result stays in PBMS.

## The plugin seams

Three places, so the same build can serve another project or another identity
system:

1. **The identity system behind eSignet.** eSignet's mock plugin calls
   `MOSIP_ESIGNET_MOCK_DOMAIN_URL` + `/v1/mock-identity-system/...`
   (`v2/kyc-auth`, `v3/kyc-exchange`, `keys.json`, `send-otp`). `bims.py`
   speaks exactly that contract. For UNHCR, either expose the same contract
   in front of BIMS, or write an eSignet authenticator plugin for BIMS and set
   `plugin_name_env`. **Nothing in PBMS changes.**
2. **The identity provider.** PBMS → *Master Data* → **Authentication
   (eSignet)**. Issuer, internal URL, ACR (biometrics only), the claims asked
   for, which claim must equal the beneficiary's ID, and validity. Any OpenID
   Connect provider works: set *Kind* to *Other OpenID Connect* and give its
   endpoints.
3. **What is authenticated.** `g2p_beneficiary_authentication` knows nothing
   about refugees. Another programme inherits `g2p.beneficiary.auth.mixin`
   and says which ID the person must prove:

   ```python
   class MyBenefit(models.Model):
       _inherit = ["g2p.beneficiary.auth.mixin"]
       def _beneficiary_auth_subject(self):
           return self.national_id
   ```

   Its buttons call `action_beneficiary_authenticate`. The record then has
   `beneficiary_auth_fresh` and `beneficiary_auth_reference`, and
   `_beneficiary_auth_consume()` makes one authentication serve one handover.

## What the callback checks

`models/transaction.py`, all on the server. The browser carries only the code.

| Check | Stops |
|---|---|
| `state` is an attempt **this officer** started less than 15 min ago | a replayed or stolen callback link |
| code exchanged with `private_key_jwt` (key held in PBMS) and PKCE S256 | a stolen code |
| id_token signature against eSignet's JWKS (PS256), `iss`, `aud`, `exp`, `nonce` | a forged or replayed token |
| `acr` is `mosip:idp:acr:biometrics` | completing with a weaker method |
| user info signature, and same `sub` as the id_token | mixing two people's answers |
| `individual_id` **equals the household's ProGres ID** | the officer typing someone else's ID, or that person standing at the scanner |
| handover needs an unused authentication younger than 30 min | one authentication serving two handovers |

**Kept:** who started it, when, the outcome, the authenticated ID, the BIMS
reference and the method (`acr`). See *Authentication log*.
**Not kept:** the tokens or any other claim. No profile data exists anyway:
BIMS returns only `sub`, the ProGres ID (if the refugee consents) and the
reference.

## Running it

```bash
cd refugee-registry
./run.sh                # the usual stack (eSignet is NOT part of it)
./run.sh esignet        # eSignet + MOCK BIMS + MOCK scanner, ~1 GB RAM;
                        # registers PBMS as an eSignet client
./run.sh esignet-check  # one biometric login through the real eSignet, no browser
./run.sh esignet-check UGA-00423318 UGA-00431145   # wrong person: must fail
./run.sh esignet-stop
```

`./run.sh esignet` needs the PBMS addons installed (`./run.sh` or
`./run.sh pbms` does that). It is idempotent: it re-attaches the login page to
the platform network, which is recreated on every platform start, and
re-registers the client (update, not duplicate).

| Port | What |
|---|---|
| 18110 | eSignet login page and API (the issuer) |
| 127.0.0.1:4501 | MOCK scanner. Open `/` to choose **who is at the scanner** |
| 18112 | MOCK BIMS. `/__mock__/log` says why each match passed or failed |

### Demo (3 minutes, after step 9)

1. Open the scanner page **http://127.0.0.1:4501/** in a second tab and put
   the household's ProGres ID "at the scanner".
2. PBMS → the programme → *Cycles & entitlements* → the active cycle →
   **Authenticate** on that household.
3. On eSignet: type the same ProGres ID in *UIN/VID* → **Scan and Verify** →
   **Allow**. You are back on the cycle; the row is **Authenticated**.
4. **Record handover** → **Collected**.
5. To show a refusal, put a *different* person at the scanner and try again.
   eSignet says *Biometric authentication failed*. Or type and scan someone
   else's ID: eSignet accepts, and PBMS refuses ("Authenticated as …, but this
   is …'s entitlement").

Every ID in `progres_individuals.json` is enrolled, including the demo-seed
households. `UGA-00402277` (inactive in ProGres) always fails.

## Traps

* **The scanner needs `uvicorn --http h11`.** The default parser (httptools)
  answers "Invalid HTTP request" to MOSIPDISC / MOSIPDINFO / CAPTURE before the
  app sees them. The compose file sets it.
* **CORS must name the SBI verbs.** Starlette expands `allow_methods=["*"]` to
  the standard verbs only, and the browser then refuses CAPTURE.
* **eSignet's CSRF token is the masked one from the body** of
  `GET /v1/esignet/csrf/token`, not the cookie value (Spring Security 6).
* **eSignet signs with PS256**, not RS256.
* **Two origins.** The browser uses `http://localhost:18110`; Odoo uses
  `http://refugee-esignet-ui:3000`. Tokens are checked against the public
  issuer, and the client assertion's `aud` is the public token endpoint.
* **The client id comes from the key** (`rpcms-pbms-<thumbprint>`). A new key
  is a new client, so register again (`./run.sh esignet` does).
* **Volumes:** `refugee-esignet_esignet_pgdata` (clients, consents, eSignet's
  keys) and `refugee-esignet_esignet_keystore` (the key that unlocks them).
  Losing only the keystore makes the database's keys unreadable; drop both or
  neither.
* The eSignet page labels the ID box *UIN/VID* (MOSIP's wording); type the
  ProGres ID there.

## Not done (decisions for OPM / UNHCR)

* **The national assistance ledger is not written.** A handover is recorded
  on the PBMS entitlement only, so the AMP *delivered* figure (read from the
  registry's ledger) does not move, and the cross-partner duplicate rule does
  not see PBMS handovers. Writing the ledger needs a registry endpoint PBMS can
  call, since PBMS only reads the registry today. Decide before building it.
* **Real BIMS.** Needs UNHCR's agreement and an API (see the eSignet
  feasibility notes in `docs/WORKLOG.md`, 3 Dec 2026): who runs eSignet, which
  modalities, real SBI-certified devices, encryption of captures with BIMS's
  certificate.
* **Proxy collection** (someone collecting for the household), **offline
  distribution points**, and what happens to uncollected entitlements when a
  cycle closes: not designed.
* The 30-minute validity is a placeholder, set on the provider.
