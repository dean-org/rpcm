# openg2p-registry-refugee-extension

The refugee domain package for the OpenG2P registry platform — the registry
behind Uganda's refugee partnership coordination work.

Selected at run time by:

```
REGISTRY_EXTENSION_MODULE=openg2p_registry_refugee_extension
```

## Registers

| Register | Kind | Purpose |
|---|---|---|
| `NGOPartner` | REGISTER | Organisation, URSB registration, NGO Bureau permit + expiry, operating areas, compliance and MoU status |
| `RefugeeHousehold` | REGISTER | The household assistance is recorded against. The ProGres ID is an **identifier only** |
| `AssistanceLedger` | REGISTER | The one shared ledger across every partner |
| `AssistanceReferral` | TABLE | A blocked duplicate attempt, referred for review |
| `SelfRelianceSurvey` | TABLE | Survey rounds; the index is an illustrative placeholder |
| `IdRenewalRequest` | TABLE | ID expiry flags and appointments |

## Three rules enforced here

1. **Assistance is recorded, never paid.** No entitlement or disbursement columns.
2. **ProGres v4 is authentication only.** `ProgresAuthResult` carries an
   outcome, a reference and a timestamp, and has no field for a name,
   photograph, date of birth, sex, nationality or case history.
3. **One shared ledger**, with the duplicate rule in the database:
   `UNIQUE (household_progres_id, assistance_type, cycle_code)`, plus a
   separate `UNIQUE (client_event_uuid)` so a retried offline sync is
   recognised as a retry rather than flagged as double-dipping.

## Connectors

ProGres v4, URSB, NGO Bureau, UGPass, AMP and NIMES each sit behind an abstract
interface in `connectors/base.py`, with one HTTP implementation serving both
the mock and a real endpoint. Swapping one in is configuration:

```
REFUGEE_PROGRES_CONNECTOR=http
REFUGEE_PROGRES_BASE_URL=https://progres-gateway.example.org
```

All demo data is fictional.
