# 13 — Biometric authentication at distribution (eSignet)

> Branch `abhay_develop`, 3 December 2026. Read [06 PBMS](06-pbms.md) and
> [10 Mocks](10-mocks.md) first.

## What it does

Distribution is the step after entitlements are assigned (rebuilt 10 Dec 2026;
the first version of 3 Dec authenticated a household against "its" ProGres
ID, which stopped existing when every member got their own on 8 Dec).

**Who receives it** is set on the programme (*Who receives it*, first tab):

| Setting | Lines per household | Amount | Who is verified |
|---|---|---|---|
| Whole household (cash for food, shelter…) | 1, for the head | per household | the head |
| Children (under 18) | 1 per child | per child | an adult of the household (the head unless the officer picks another) |
| Adults (18+), Female / Male members, Members aged 60+, Every member | 1 per eligible person | per person | each adult themselves; a minor's share as for children |

For a group, PBMS computes the household's entitlement itself: the
entitlement rule's **multiplier** is the household's count of that group
(`number_of_children`, `number_of_adult_members`, …), so three children get
three times the amount. The lines are made from the registry's member list
with the same test (`RECIPIENTS` in `models/rpcms_db.py`), so the two agree.
Rules on a group's count (e.g. *Children ≥ 1*) suggest the setting; once any
aid has been distributed it can no longer change.

On the active cycle, **Distribution** opens the desk: one row per person to
receive a share. The officer:

1. for a child, checks **Collected by** (an adult of the same household);
2. presses **Verify**. The browser goes to the **eSignet** login page; the
   person collecting types their own ProGres ID, presses **Scan and Verify**,
   and the fingerprint (or face) is matched by **UNHCR BIMS** (mocked);
3. lands back on the row: **Verified**, for 30 minutes, with the BIMS
   reference (`BIMS-AUTH-…`);
4. hands the aid over and presses **Mark distributed**. The row becomes
   **Distributed**, gets a receipt number (`RCPT-2026-000001`…) and the
   **receipt** (A5 PDF) opens for printing. **Receipt** prints it again,
   marked COPY.

| Status | Meaning | Buttons |
|---|---|---|
| Not verified | nobody has proved to be the collector yet | Verify |
| Verified | biometric match within the last 30 min, not yet used | Mark distributed |
| Verification expired | matched, but too long ago | Verify |
| Distributed | handed over; final; has a receipt | Receipt |
| Superseded | a later assignment no longer lists the household | — |

The household's entitlement shows *2 of 3* distributed; the cycle shows
**People to receive**, **Verified now**, **Distributed** and **Distributed
value**. Changing who collects drops a verification (it proved someone
else). A refresh that changes nothing keeps the lines and their
verifications; a household that has received anything is never re-assigned.

The receipt names the programme, cycle, household, the person it was **for**
(name, ProGres ID), who **collected** it if not them, the assistance and
value, the partner, the verification reference and the officer, with lines
for a signature or thumbprint. RPCMS records what was handed over. It pays
nothing.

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
| Who receives it, distribution lines, receipt | `rpcms-pbms/odoo/g2p_refugee_programme/` (`models/distribution.py`, `views/distribution_view.xml`, `report/distribution_receipt.xml`) | ours, RPCMS |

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
| `individual_id` **equals the collector's own ProGres ID** | the officer typing someone else's ID, or that person standing at the scanner |
| distribution needs an unused verification younger than 30 min | one verification serving two shares |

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

1. Open the scanner page **http://127.0.0.1:4501/** in a second tab.
2. PBMS → the programme → *Cycles & entitlements* → the active cycle →
   **Distribution**. Pick a row; note the ProGres ID of the person who
   collects (the recipient, or *Collected by* for a child).
3. On the scanner page, put that ProGres ID "at the scanner".
4. **Verify** → on eSignet type the same ProGres ID in *UIN/VID* → **Scan and
   Verify** → **Allow**. You are back on the row: **Verified**.
5. **Mark distributed** → the receipt opens; the row is **Distributed**.
6. To show a refusal, put a *different* person at the scanner and try again.
   eSignet says *Biometric authentication failed*. Or type and scan someone
   else's ID: eSignet accepts, and PBMS refuses ("Authenticated as …, but this
   is …'s entitlement").

Every ID in `progres_individuals.json` is enrolled, including the demo-seed
households. `UGA-00402277` (inactive in ProGres) always fails.

## Traps

* **eSignet cannot be restarted in place.** Its start script unzips the HSM
  client into the container's own filesystem; a second start (a reboot, a
  crash, `docker start`) finds the files, `unzip` waits for "replace?", gets
  no answer, and the container restarts in a loop (`docker logs` shows only
  `replace client/libpkcs11-proxy.so.0.1?`). `./run.sh esignet` therefore
  recreates the container unless eSignet is already answering. By hand:
  `docker compose -f docker-compose.esignet.yaml up -d --force-recreate --no-deps esignet`.
  The data is in the volumes, so nothing is lost.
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

* **The national assistance ledger is not written.** A distribution is
  recorded on the PBMS distribution line only, so the AMP *delivered* figure (read from the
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
* **Ages are as registered.** A child who turned 18 since registration is
  still a child until the household is updated in the registry.
* **Proxy collection** beyond the household (a neighbour collecting for an
  elderly person) is not built: only an adult of the same household may
  collect, and only for a minor.
