# 10 — The mocked external systems

**Every external system is a mock.** None is the real system and none sends
anything anywhere. They exist so the demo can show failure as well as success,
and so the connector code (`ext/connectors/http.py`) is exercised over real HTTP.

## 1. One image, one service per container

`refugee-registry/mocks/` builds **one** image, `refugee-mocks:local`
(`python:3.11-slim`, pinned `fastapi`, `uvicorn`, `pydantic`, `cryptography`).
`MOCK_SERVICE` picks which app `refugee_mocks/main.py` builds. Two more,
`bims` (UNHCR BIMS biometric matching) and `sbi` (the biometric scanner), run
behind eSignet in `docker-compose.esignet.yaml` and are described in
[13](13-biometric-distribution-esignet.md):

| Container | `MOCK_SERVICE` | Host port | App factory | Endpoints the registry calls |
|---|---|---|---|---|
| `refugee-mock-progres` | `progres` | 18101 | `progres.create_app` | `POST /v4/authenticate {progres_id, biometric}` → `{outcome YES\|NO, reference PGV4-AUTH-<date>-<6 hex>, authenticated_at, is_mock}` |
| `refugee-mock-ursb` | `ursb` | 18102 | `compliance.create_ursb_app` | `GET /registrations/{no}` → `{passed, reference, checked_at, detail}` |
| `refugee-mock-ngo-bureau` | `ngo-bureau` | 18103 | `compliance.create_ngo_bureau_app` | `GET /permits/{no}` → `{…, permit_expiry}` |
| `refugee-mock-ugpass` | `ugpass` | 18104 | `ugpass.create_app` | `POST /sign`, `GET /verify/{sha256}` — **nothing calls it** |
| *(not running)* | `amp`, `nimes` | — | `reporting.create_amp_app`, `create_nimes_app` | Code exists; no container is defined |

Every mock also serves `GET /__mock__/whoami` (`{"is_mock": true, …}`).

## 2. The rules each mock applies

| Mock | Says YES / passes when | Otherwise |
|---|---|---|
| ProGres | the ID is in the catalogue **and** `active` | `NO` — never a reason (the real system would not leak case information) |
| URSB | registration number known and `ACTIVE` | `passed=false` with "No such registration…" or "status is DISSOLVED" |
| NGO Bureau | permit known and valid | `passed=false`; returns `permit_expiry` either way when known |

Unknown identifiers fail. The connector turns an HTTP error or timeout into
`UNAVAILABLE` (ProGres) or a logged non-check (URSB/NGO Bureau).

## 3. The data files — the source of truth for "what to type"

`mocks/data/` is copied into the image and read at import time by
`refugee_mocks/seed.py` (whose in-file dicts are only a fallback).
`tests/test_demo_data_files.py` validates both files.

### `progres_individuals.json` — which ProGres IDs authenticate

| Range | Meaning |
|---|---|
| `UGA-004xxxxx` | Named cases, free to register. **`UGA-00402277` is inactive ⇒ NO** |
| `UGA-00500001`–`00500014` | Used by `./run.sh demo-seed`, registered **in** a programme (`-01`…`-08` PRG-2026-001, `-09`…`-14` PRG-2026-002) ⇒ the form refuses them as duplicates. Five are in a **second** programme too (8 Dec 2026): `-01`, `-03`, `-05` in PRG-2026-003 (school support) and `-02`, `-06` in PRG-2026-004 (elderly support — `-02` has a member aged 70, `-06` a head aged 60) |
| `UGA-00500015`–`00500024` | Used by `./run.sh demo-seed` as the **unassigned pool**: registered, ProGres-authenticated, in no programme, every one in a Bidibidi zone (three in Zone 1, three in Zone 2, one in Zone 3, two in Zone 4, one in Zone 5). This is what the Assign households screen works over (05 Trace G) |
| `UGA-0060xxxx` | Free spares for registering live (`UGA-00600001` … `UGA-00600020`) |
| anything else | `NO` |

The `_note` fields (names, household suggestions) are for the demo operator
only. **RPCMS never receives them** — ProGres returns only yes/no, reference, time.

### `ngo_partners.json` — the seven fictional partners

| Ref | Name | URSB | NGO Bureau | Outcome | `demo-seed` |
|---|---|---|---|---|---|
| PRT-412900 | West Nile Relief Partners | ACTIVE | VALID (→ 2026-12-31) | COMPLIANT | loaded **READY** (validated; the seed no longer signs an MoU — `SIGN_MOU = False`), linked to PRG-2026-001 and PRG-2026-003. Works in **Bidibidi Zone 1** (`UG-WN-YUM-BDB-Z1`) since 8 Dec 2026 — every operating area is now a zone (it was the whole West Nile region from 25 Nov) |
| PRT-318742 | Nile Hope Uganda | ACTIVE | VALID | COMPLIANT | loaded PENDING — validate live. Works in **Bidibidi Zone 2**: link it to PRG-2026-001 and the Zone 2 households are served by it |
| PRT-988001 | Yumbe Livelihoods Trust | DISSOLVED | EXPIRED | NON_COMPLIANT (both fail) | loaded PENDING — reject live. Bidibidi Zone 3 |
| PRT-733105 | Kiryandongo Community Aid | ACTIVE | VALID | COMPLIANT | not loaded — register live in **Pagirinya Block A** (`UG-WN-ADJ-PAG-BA`) and link to PRG-2026-002, which has no partner until then |
| PRT-561230 | Arua Women's Development Trust | ACTIVE | EXPIRED | NON_COMPLIANT (permit) | not loaded. Koboko › Lobule › Zone 1 |
| PRT-644890 | Palabek Relief Initiative | ACTIVE | VALID | COMPLIANT | not loaded. Isingiro › Nakivale › Base Camp |
| PRT-812045 | Bidibidi Youth Empowerment | ACTIVE | VALID | COMPLIANT | loaded **READY**, linked to PRG-2026-001 and PRG-2026-004, and works in **Bidibidi Zone 5** (until 10 Dec 2026 it shared Zone 1 with PRT-412900; one partner per zone is now the rule, and no two partners in this file share a zone) |

**Every `operating_area_code` is a zone** (8 Dec 2026): the registry refuses a partner whose address stops higher, and who serves a household is matched zone to zone.

The partner reference is derived from the URSB number (`PRT-` + last six
digits), so the form produces the same `PRT-…` as this file.

## 4. Making a mock fail on purpose

Every mock has a fault switch (`refugee_mocks/faults.py`):

```bash
curl -X POST localhost:18101/__mock__/fault -H 'content-type: application/json' \
     -d '{"mode": "error"}'            # ok | error (HTTP 503) | timeout | slow (+"seconds": 5)
curl      localhost:18101/__mock__/fault       # current mode
curl -X POST localhost:18101/__mock__/reset     # back to ok
```

`timeout` sleeps far beyond the connector's 10 s timeout, so it exercises the
`UNAVAILABLE` path: a household form refuses to save ("needs a connection"); the
bulk import marks the household `PROGRES_UNAVAILABLE` and moves on.

**If ProGres refuses every ID during a demo, a fault was left on** —
`POST /__mock__/reset`.

## 5. Discovery endpoints (mock-only)

`GET /__mock__/known-ids` (ProGres) and `GET /__mock__/known-partners`
(URSB, NGO Bureau) list what each mock recognises. The real systems would never
offer this; it exists so an operator knows what to type.

## 6. Replacing a mock with the real system

The calling code does not change:
1. Set `REFUGEE_<SYSTEM>_BASE_URL` on the registry containers to the real URL and
   `REFUGEE_<SYSTEM>_CONNECTOR=http` (drives the "MOCK" badge only).
2. Add authentication and any payload differences to the matching class in
   `ext/connectors/http.py`. `ProgresAuthResult` must not grow fields (R2).
3. Remove the mock container from `docker-compose.yaml`.
