#!/usr/bin/env python3
"""RPCMS demo dataset. IDEMPOTENT and NON-DESTRUCTIVE.

    ./run.sh demo-seed

Runs inside the registry image (the extension's models and the mocked
ProGres / URSB / NGO Bureau connectors are installed there) and drives PBMS
through its own back-office actions over JSON-RPC - the same buttons a
programme officer presses in PBMS.

ALL PEOPLE AND ORGANISATIONS ARE FICTIONAL. It only inserts what is missing:
a record that already exists - including one typed in by hand - is left as is.

  Registry partners (from mocks/data/ngo_partners.json, those with _demo_seed)
    PRT-412900  West Nile Relief Partners  validated              -> ready, linked
    PRT-318742  Nile Hope Uganda           compliant, pending     -> validate live
    PRT-988001  Yumbe Livelihoods Trust    not compliant          -> reject live
  PBMS programmes (addon g2p_refugee_programme)
    PRG-2026-001  Bidibidi Cash for Food 2026     complete: eligibility approved,
                                                  cycle 2026-11 active, entitlements
    PRG-2026-002  Adjumani Shelter Support 2026   partner linked, 6 households,
                                                  ready for Run eligibility
"""

import asyncio
import json
import os
import sys
import time
import urllib.request
from datetime import date, datetime, timezone

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from openg2p_registry_refugee_extension.connectors.factory import get_connector
from openg2p_registry_refugee_extension.register_domain.models import (
    G2PRegisterHouseholdMember,
    G2PRegisterNGOPartner,
    G2PRegisterRefugeeHousehold,
)
from openg2p_registry_refugee_extension.register_domain.services.intake_validation import (
    G2PRefugeeIntakeFormDataService,
)

SEEDER = "demo-seed"
REGISTRY_DSN = os.environ.get(
    "REGISTRY_DB_DSN", "postgresql+asyncpg://registry_user:functest123@postgres:5432/refugee_registry")
MASTER_DSN = os.environ.get(
    "MASTER_DATA_DB_DSN", "postgresql+asyncpg://master_data_user:functest123@postgres:5432/master_data")
ODOO = os.environ.get("PBMS_ODOO_URL", "http://refugee-pbms-odoo:8069").rstrip("/")
ODOO_DB, ODOO_USER, ODOO_PW = (os.environ.get("PBMS_ODOO_DB", "pbms"),
                               os.environ.get("PBMS_ODOO_USER", "admin"),
                               os.environ.get("PBMS_ODOO_PASSWORD", "admin"))

# The partners come from mocks/data/ngo_partners.json, read through the URSB
# mock's catalogue endpoint: one file describes a partner, what the checks
# answer about it, and whether the demo seed loads it. Entries without a
# "_demo_seed" key are left free to register live.
URSB_URL = os.environ.get("REFUGEE_URSB_BASE_URL", "http://refugee-mock-ursb:8000").rstrip("/")


def demo_partners():
    with urllib.request.urlopen(f"{URSB_URL}/__mock__/known-partners", timeout=30) as r:
        catalogue = json.load(r)["partners"]
    return [p for p in catalogue if p.get("_demo_seed")]

# `partners` is a LIST because one programme is routinely served by several -
# that is the case the assignment screens exist for. PRG-2026-001 has two, in
# the same settlement, so a pool of Bidibidi households can be split between
# them by zone.
#
# `donor` is what the programme's AMP record commits. A programme draws its
# budget from one AMP record, so `total` is the commitment, not a second figure
# typed next to it - PBMS writes it from the record.
PROGRAMMES = [
    {"code": "PRG-2026-001", "description": "Bidibidi Cash for Food 2026",
     "start": "2026-01-01", "end": "2026-12-31", "benefit_type": "CASH_FOR_FOOD",
     "amount": 150000, "total": 5000000, "targets": ["UG-WN-YUM-BDB"],
     "donor": "West Nile Resilience Fund",
     "partners": ["PRT-412900", "PRT-812045"], "complete": True},
    {"code": "PRG-2026-002", "description": "Adjumani Shelter Support 2026",
     "start": "2026-06-01", "end": "2027-05-31", "benefit_type": "SHELTER_SUPPORT",
     "amount": 300000, "total": 9000000, "targets": ["UG-WN-ADJ"],
     "donor": "DANIDA Uganda Window",
     "partners": ["PRT-412900"], "complete": False},
]

# REGISTERED, BUT ASSIGNED TO NOBODY - the pool the assignment screens work
# over, and what a CSV import leaves behind now that the programme and the
# partner are not in the file.
#
# The locations are deliberately UNEVEN, because real files are:
#   * five give a zone, which is what a careful partner records;
#   * three give only the settlement, Bidibidi, with no zone at all;
#   * two give only the district, Yumbe.
# A household recorded at Bidibidi belongs to every zone inside it, so a zone
# filter must show it too. That is the behaviour the screens' location filter
# exists for, and a demo in which every household had a zone would never show
# it. See assignment/service.py.
UNASSIGNED = [
    ("UGA-00500015", "UG-WN-YUM-BDB-Z1", "Josephine Anek:F:41:HEAD|Okello Opio:M:44:SPOUSE|Brenda Aber:F:16:CHILD|Denis Ocen:M:11:CHILD"),
    ("UGA-00500016", "UG-WN-YUM-BDB-Z1", "Santo Draru:M:35:HEAD|Winnie Candiru:F:30:SPOUSE|Gift Ayikoru:F:4:CHILD"),
    ("UGA-00500017", "UG-WN-YUM-BDB-Z2", "Florence Ajok:F:52:HEAD|Patrick Oyet:M:21:CHILD|Immaculate Lamwaka:F:18:CHILD|Bosco Komakech:M:13:CHILD"),
    ("UGA-00500018", "UG-WN-YUM-BDB-Z2", "Alfred Ssentongo:M:67:HEAD|Jane Nakato:F:63:SPOUSE"),
    ("UGA-00500019", "UG-WN-YUM-BDB-Z4", "Rehema Namara:F:27:HEAD|Shafik Mugisha:M:6:CHILD|Zainab Namara:F:2:CHILD"),
    ("UGA-00500020", "UG-WN-YUM-BDB", "Christine Adoch:F:33:HEAD|Morris Oryema:M:37:SPOUSE|Trevor Oryema:M:8:CHILD|Mercy Akidi:F:5:CHILD"),
    ("UGA-00500021", "UG-WN-YUM-BDB", "Hassan Abdallah:M:48:HEAD|Fatuma Hassan:F:44:SPOUSE|Amina Hassan:F:19:CHILD|Yusuf Hassan:M:15:CHILD|Nasra Hassan:F:12:CHILD"),
    ("UGA-00500022", "UG-WN-YUM-BDB", "Beatrice Atim:F:72:HEAD|Simon Odong:M:40:CHILD"),
    ("UGA-00500023", "UG-WN-YUM", "Godfrey Aliker:M:29:HEAD|Harriet Lalam:F:26:SPOUSE|Baby Aliker:F:1:CHILD"),
    ("UGA-00500024", "UG-WN-YUM", "Sylvia Kebirungi:F:38:HEAD|Edgar Tumwine:M:17:CHILD|Pearl Kebirungi:F:14:CHILD|Arnold Tumwine:M:9:CHILD"),
]

# progres id, zone code, members "name:sex:age:relationship|..."
HOUSEHOLDS = {
    "PRG-2026-001": [
        ("UGA-00500001", "UG-WN-YUM-BDB-Z3", "Mary Poni:F:38:HEAD|James Lado:M:41:SPOUSE|Rose Kiden:F:15:CHILD|John Wani:M:12:CHILD|Sarah Ajonye:F:9:CHILD|David Jada:M:6:CHILD|Esther Gune:F:2:CHILD"),
        ("UGA-00500002", "UG-WN-YUM-BDB-Z3", "Paul Taban:M:45:HEAD|Betty Akello:F:39:SPOUSE|Peter Loku:M:17:CHILD|Lucy Keji:F:13:CHILD|Simon Lemi:M:8:CHILD|Anna Juan:F:70:PARENT"),
        ("UGA-00500003", "UG-WN-YUM-BDB-Z1", "Agnes Yangi:F:33:HEAD|Martin Kenyi:M:14:CHILD|Joy Achan:F:11:CHILD|Daniel Modi:M:7:CHILD|Grace Sunday:F:4:CHILD"),
        ("UGA-00500004", "UG-WN-YUM-BDB-Z4", "Moses Lomoro:M:52:HEAD|Rebecca Ayaa:F:47:SPOUSE|Charles Ladu:M:19:CHILD|Viola Poni:F:16:CHILD|Isaac Gala:M:10:CHILD"),
        ("UGA-00500005", "UG-WN-YUM-BDB-Z2", "Helen Jore:F:29:HEAD|Robert Soro:M:31:SPOUSE|Alice Mogga:F:6:CHILD|Samuel Wani:M:3:CHILD"),
        ("UGA-00500006", "UG-WN-YUM-BDB-Z5", "Joseph Aloro:M:60:HEAD|Margaret Ikwe:F:55:SPOUSE|Stella Lagu:F:24:CHILD"),
        ("UGA-00500007", "UG-WN-YUM-BDB-Z1", "Night Asha:F:22:HEAD|Brian Juma:M:1:CHILD"),
        ("UGA-00500008", "UG-WN-YUM-BDB-Z2", "Emmanuel Tombe:M:36:HEAD|Christine Dawa:F:34:SPOUSE|Patrick Lasu:M:12:CHILD|Mercy Ojja:F:9:CHILD|Henry Kose:M:5:CHILD|Florence Nyoka:F:2:CHILD"),
    ],
    "PRG-2026-002": [
        ("UGA-00500009", "UG-WN-ADJ-PAG-BA", "Deng Garang:M:44:HEAD|Achol Deng:F:40:SPOUSE|Mabior Deng:M:18:CHILD|Nyandeng Deng:F:15:CHILD|Kuol Deng:M:12:CHILD|Ayen Deng:F:9:CHILD|Majok Deng:M:6:CHILD|Abuk Deng:F:3:CHILD"),
        ("UGA-00500010", "UG-WN-ADJ-PAG-BB", "Nyibol Akech:F:36:HEAD|Chol Akech:M:14:CHILD|Adut Akech:F:11:CHILD|Bol Akech:M:8:CHILD|Ajak Akech:F:5:CHILD"),
        ("UGA-00500011", "UG-WN-ADJ-NYU-BA", "Lual Makuei:M:39:HEAD|Akuol Lual:F:35:SPOUSE|Garang Lual:M:7:CHILD|Aluel Lual:F:4:CHILD"),
        ("UGA-00500012", "UG-WN-ADJ-NYU-BB", "Rebecca Nyandit:F:58:HEAD|Peter Kuol:M:30:CHILD|Mary Ajok:F:26:CHILD"),
        ("UGA-00500013", "UG-WN-ADJ-NYU-BC", "Ater Mading:M:47:HEAD|Nyakuoth Ater:F:43:SPOUSE|Thon Ater:M:20:CHILD|Akon Ater:F:16:CHILD|Mayen Ater:M:12:CHILD|Achan Mading:F:70:PARENT"),
        ("UGA-00500014", "UG-WN-ADJ-PAG-BA", "Awut Bior:F:24:HEAD|Kur Bior:M:2:CHILD"),
    ],
}


# ------------------------------------------------------------------- odoo rpc
_uid = None


def rpc(service, method, *args):
    body = json.dumps({"jsonrpc": "2.0", "method": "call", "id": 1,
                       "params": {"service": service, "method": method, "args": list(args)}})
    req = urllib.request.Request(f"{ODOO}/jsonrpc", body.encode(), {"content-type": "application/json"})
    r = json.load(urllib.request.urlopen(req, timeout=120))
    if r.get("error"):
        data = r["error"].get("data") or {}
        raise RuntimeError(data.get("message") or r["error"].get("message"))
    return r.get("result")


def odoo(model, method, *args, **kw):
    global _uid
    if _uid is None:
        _uid = rpc("common", "login", ODOO_DB, ODOO_USER, ODOO_PW)
    return rpc("object", "execute_kw", ODOO_DB, _uid, ODOO_PW, model, method, list(args), kw)


def say(*parts):
    print("  " + " ".join(str(p) for p in parts), flush=True)


# ------------------------------------------------------------------ registry
def naive(dt):
    return dt.replace(tzinfo=None) if dt and dt.tzinfo else dt


def utcnow():
    return datetime.now(timezone.utc).replace(tzinfo=None)


async def geo_values():
    from sqlalchemy import text

    engine = create_async_engine(MASTER_DSN)
    async with engine.connect() as conn:
        rows = (await conn.execute(text(
            "select v.level_value_id, v.level_value_mnemonic, l.level_mnemonic, "
            "v.parent_level_value_id from g2p_geo_level_values v "
            "join g2p_geo_levels l on l.level_id = v.level_id"))).all()
    await engine.dispose()
    return {r[0]: {"code": r[0], "name": r[1], "level": r[2], "parent": r[3]} for r in rows}


def chain(values, code):
    out = []
    while code and code in values:
        out.insert(0, values[code])
        code = values[code]["parent"]
    return out


def hierarchy(ch):
    return {"hierarchy": [{"level_mnemonic": c["level"], "level": c["level"],
                           "level_value_id": c["code"], "level_value_mnemonic": c["name"]}
                          for c in ch], "lowest_level_value_id": ch[-1]["code"]}


async def seed_partners(Session, values):
    for spec in demo_partners():
        ref, name = spec["partner_ref"], spec["name"]
        ursb_no, permit_no = spec["ursb_registration_no"], spec["ngo_bureau_permit_no"]
        state = spec["_demo_seed"]
        profile = spec["_demo_profile"]
        area, sector = profile["operating_area_code"], profile["sector_code"]
        director, contact = profile["country_director"], profile["contact_person"]
        async with Session() as s:
            existing = await s.scalar(select(G2PRegisterNGOPartner).where(
                (G2PRegisterNGOPartner.functional_record_id == ref)
                | (G2PRegisterNGOPartner.ursb_registration_no == ursb_no)))
            if existing:
                if state == "READY" and existing.created_by == SEEDER:
                    make_ready(existing)
                    await s.commit()
                say("partner", ref, "exists -", existing.organisation_name,
                    existing.validation_status, existing.mou_status)
                continue
            ursb = await get_connector("ursb").verify_registration(ursb_no)
            ngo = await get_connector("ngo_bureau").verify_permit(permit_no)
            compliance = G2PRefugeeIntakeFormDataService._compliance(
                ursb.passed, ngo.passed, ngo.permit_expiry)
            ch = chain(values, area)
            lv = {c["level"]: c["code"] for c in ch}
            now = utcnow()
            p = G2PRegisterNGOPartner(
                functional_record_id=ref, organisation_name=name, ursb_registration_no=ursb_no,
                ursb_verified=ursb.passed, ursb_check_reference=ursb.reference,
                ursb_checked_at=naive(ursb.checked_at), ngo_bureau_permit_no=permit_no,
                ngo_bureau_verified=ngo.passed, ngo_bureau_check_reference=ngo.reference,
                ngo_bureau_checked_at=naive(ngo.checked_at),
                permit_expiry_date=date.fromisoformat(ngo.permit_expiry)
                if isinstance(ngo.permit_expiry, str) else ngo.permit_expiry,
                compliance_status=compliance, validation_status="PENDING", mou_status="DRAFT",
                operating_region=lv.get("region"), operating_districts=lv.get("district"),
                operating_settlements=lv.get("settlement"), operating_zones=lv.get("zone"),
                sectors=sector, geo_lowest_level_value_id=area, geo_code_hierarchy_json=hierarchy(ch),
                country_director=director, contact_person=contact,
                contact_email=profile.get("contact_email")
                or f"{contact.split()[0].lower()}@example.org",
                created_by=SEEDER, created_at=now, last_approved_at=now,
                last_approved_by=SEEDER, record_status="ACTIVE")
            if state == "READY":
                make_ready(p)
            s.add(p)
            await s.commit()
            say("partner", ref, name, compliance, p.validation_status, p.mou_status)


# The MoU is out of the flow (25 Nov 2026): validation alone makes a seeded
# partner ready. The signing below is kept, switched off, for when it returns.
SIGN_MOU = False


def make_ready(p):
    """What validating (step 3) records, for a seeded partner - and, while the
    MoU was part of the flow, signing (step 4)."""
    today = date.today()
    if (p.validation_status or "PENDING") == "PENDING" and p.compliance_status == "COMPLIANT":
        p.validation_status, p.validated_by, p.validated_at = "VALIDATED", SEEDER, utcnow()
        p.validation_note = "Seeded: URSB and NGO Bureau checks passed."
    if SIGN_MOU and p.validation_status == "VALIDATED" and p.mou_status != "SIGNED":
        p.mou_status, p.mou_signed_at = "SIGNED", utcnow()
        p.mou_signed_by = "Commissioner for Refugees, OPM"
        p.mou_reference = p.mou_reference or f"OPM/DoR/{p.functional_record_id}/{today.year}"
        p.mou_valid_from = p.mou_valid_from or today
        p.mou_valid_to = p.mou_valid_to or today.replace(year=today.year + 1)


async def seed_households(Session, values, code, partner):
    progres = get_connector("progres")
    for progres_id, zone, spec in HOUSEHOLDS[code]:
        async with Session() as s:
            if await s.scalar(select(G2PRegisterRefugeeHousehold.internal_record_id).where(
                    G2PRegisterRefugeeHousehold.functional_record_id == progres_id)):
                continue
            auth = await progres.authenticate(progres_id, b"face")
            if auth.outcome != "YES":
                say("household", progres_id, "NOT authenticated by ProGres - skipped")
                continue
            members = []
            for part in spec.split("|"):
                n, sex, age, rel = part.split(":")
                members.append({"member_name": n, "sex": "FEMALE" if sex == "F" else "MALE",
                                "age": int(age), "relationship_to_head": rel})
            ch = chain(values, zone)
            lv = {c["level"]: c["code"] for c in ch}
            now = utcnow()
            hh = G2PRegisterRefugeeHousehold(
                functional_record_id=progres_id, progres_id=progres_id,
                # ID expiry is PAUSED with the ID renewal flow (25 Nov 2026).
                # id_expiry_date=date(2028, 6, 30),
                household_size=len(members),
                number_of_children=sum(m["age"] < 18 for m in members),
                number_of_female_members=sum(m["sex"] == "FEMALE" for m in members),
                number_of_male_members=sum(m["sex"] == "MALE" for m in members),
                region=lv.get("region"), district=lv.get("district"),
                settlement=lv.get("settlement"), zone=lv.get("zone"),
                geo_lowest_level_value_id=zone, geo_code_hierarchy_json=hierarchy(ch),
                programme_code=code, registered_by_partner=partner,
                last_auth_outcome=auth.outcome, last_auth_reference=auth.reference,
                last_auth_at=naive(auth.authenticated_at).date() if auth.authenticated_at else now.date(),
                created_by=SEEDER, created_at=now, last_approved_at=now,
                last_approved_by=SEEDER, record_status="ACTIVE")
            s.add(hh)
            await s.flush()
            for m in members:
                s.add(G2PRegisterHouseholdMember(
                    link_internal_record_id=hh.internal_record_id, household_progres_id=progres_id,
                    created_by=SEEDER, created_at=now, last_approved_at=now,
                    last_approved_by=SEEDER, record_status="ACTIVE", **m))
            await s.commit()
            say("household", progres_id, code, f"size {len(members)}")


async def seed_unassigned(Session, values):
    """Registered households with no partner and no programme.

    Exactly what an approved CSV import leaves behind: real households, in the
    register, authenticated by ProGres, waiting for OPM to decide who serves
    them. Without these the two assignment screens open on an empty list and
    there is nothing to demonstrate.
    """
    for progres_id, place, spec in UNASSIGNED:
        async with Session() as s:
            if await s.scalar(select(G2PRegisterRefugeeHousehold.internal_record_id).where(
                    G2PRegisterRefugeeHousehold.functional_record_id == progres_id)):
                continue
            auth = await get_connector("progres").authenticate(progres_id, b"face")
            if auth.outcome != "YES":
                say("household", progres_id, "NOT authenticated by ProGres - skipped")
                continue
            members = []
            for part in spec.split("|"):
                n, sex, age, rel = part.split(":")
                members.append({"member_name": n, "sex": "FEMALE" if sex == "F" else "MALE",
                                "age": int(age), "relationship_to_head": rel})
            ch = chain(values, place)
            lv = {c["level"]: c["code"] for c in ch}
            now = utcnow()
            hh = G2PRegisterRefugeeHousehold(
                functional_record_id=progres_id, progres_id=progres_id,
                # ID expiry is PAUSED with the ID renewal flow (25 Nov 2026).
                # id_expiry_date=date(2028, 6, 30),
                household_size=len(members),
                number_of_children=sum(m["age"] < 18 for m in members),
                number_of_female_members=sum(m["sex"] == "FEMALE" for m in members),
                number_of_male_members=sum(m["sex"] == "MALE" for m in members),
                region=lv.get("region"), district=lv.get("district"),
                settlement=lv.get("settlement"), zone=lv.get("zone"),
                geo_lowest_level_value_id=place, geo_code_hierarchy_json=hierarchy(ch),
                # The point of these: nobody has decided yet.
                programme_code=None, registered_by_partner=None,
                last_auth_outcome=auth.outcome, last_auth_reference=auth.reference,
                last_auth_at=naive(auth.authenticated_at).date() if auth.authenticated_at
                else now.date(),
                created_by=SEEDER, created_at=now, last_approved_at=now,
                last_approved_by=SEEDER, record_status="ACTIVE")
            s.add(hh)
            await s.flush()
            for m in members:
                s.add(G2PRegisterHouseholdMember(
                    link_internal_record_id=hh.internal_record_id,
                    household_progres_id=progres_id,
                    created_by=SEEDER, created_at=now, last_approved_at=now,
                    last_approved_by=SEEDER, record_status="ACTIVE", **m))
            await s.commit()
            say("household", progres_id, f"at {place}", "unassigned")


# ---------------------------------------------------------------------- pbms
def wait_until(fn, what, timeout=180):
    end = time.time() + timeout
    while time.time() < end:
        if fn():
            return True
        time.sleep(2)
    raise RuntimeError(f"timed out waiting for {what}")


def seed_amp_record(spec, pid=None):
    """The donor commitment this programme draws on.

    One AMP record funds one programme, so an existing programme keeps the
    record it already has: re-seeding must not create a second commitment for
    money that was committed once.
    """
    if pid:
        linked = odoo("g2p.program.definition", "read", [pid],
                      fields=["rpcms_amp_record_id"])[0]["rpcms_amp_record_id"]
        if linked:
            return linked[0]
    free = odoo("g2p.amp.record", "search",
                [["donor_name", "=", spec["donor"]], ["is_available", "=", True],
                 ["state", "=", "committed"]], limit=1)
    if free:
        return free[0]
    amp = odoo("g2p.amp.record", "create",
               {"donor_name": spec["donor"], "commitment_amount": float(spec["total"]),
                "state": "committed",
                "note": f"Seeded for the RPCMS demo, for {spec['code']}."})
    ref = odoo("g2p.amp.record", "read", [amp], fields=["name"])[0]["name"]
    say("AMP record", ref, f"created for {spec['donor']}")
    return amp


def seed_programme(spec):
    code = spec["code"]
    locs = {l["code"]: l["id"] for l in odoo("g2p.refugee.location", "search_read", [], fields=["code"])}
    found = odoo("g2p.program.definition", "search", [["program_mnemonic", "=", code]])
    amp_id = seed_amp_record(spec, found[0] if found else None)
    vals = {"description": spec["description"], "rpcms_start_date": spec["start"],
            "rpcms_end_date": spec["end"], "rpcms_benefit_type": spec["benefit_type"],
            "rpcms_benefit_amount": float(spec["amount"]),
            "rpcms_amp_record_id": amp_id,
            "rpcms_total_amount": float(spec["total"]),
            "rpcms_target_location_ids": [(6, 0, [locs[c] for c in spec["targets"]])]}
    if found:
        pid = found[0]
        current = odoo("g2p.program.definition", "read", [pid],
                       fields=["rpcms_start_date", "rpcms_benefit_type", "rpcms_total_amount",
                               "rpcms_amp_record_id"])[0]
        if not current["rpcms_start_date"] or not current["rpcms_benefit_type"] \
                or not current["rpcms_total_amount"] or not current["rpcms_amp_record_id"]:
            odoo("g2p.program.definition", "write", [pid], vals)
        say("programme", code, "exists")
    else:
        pid = odoo("g2p.program.definition", "create", {
            "program_mnemonic": code, "target_registry": "refugee_household",
            "program_status": "ACTIVE", "beneficiary_list": "latest_always",
            "enrollment_frequency": "OnDemand", "disbursement_frequency": "OnDemand", **vals})
        say("programme", code, "created in PBMS")
    linked = odoo("g2p.agency.program.benefit.codes", "search_read",
                  [["program_id", "=", pid]], fields=["agency_mnemonic"])
    already = {l["agency_mnemonic"] for l in linked}
    for partner in spec["partners"]:
        if partner in already:
            continue
        ctx = {"default_program_id": pid}
        # The dialog is a list with a tick box per partner, built by its
        # default_get. Tick the one row, as an officer would.
        wid = odoo("g2p.refugee.link.partner.wizard", "create",
                   {"program_id": pid}, context=ctx)
        line = odoo("g2p.refugee.link.partner.wizard.line", "search",
                    [["wizard_id", "=", wid], ["partner_ref", "=", partner]])
        if not line:
            raise RuntimeError(f"PBMS does not list partner {partner} to link to {code}")
        odoo("g2p.refugee.link.partner.wizard.line", "write", line, {"selected": True})
        odoo("g2p.refugee.link.partner.wizard", "action_link", [wid], context=ctx)
        say("linked", partner, "to", code)
    return pid


def complete_programme(pid, code):
    prog = lambda f: odoo("g2p.program.definition", "read", [pid], fields=f)[0]  # noqa: E731
    if not prog(["rpcms_result_ids"])["rpcms_result_ids"]:
        odoo("g2p.program.definition", "action_rpcms_run_eligibility", [pid])
        say(code, "eligibility sent to PBMS")

        def done():
            lists = odoo("g2p.beneficiary.list", "search_read",
                         [["program_id", "=", pid], ["list_stage", "=", "enrollment"]],
                         fields=["eligibility_process_status"], order="id desc", limit=1)
            return lists and lists[0]["eligibility_process_status"] == "complete"
        wait_until(done, "PBMS eligibility")
        odoo("g2p.program.definition", "action_rpcms_refresh_results", [pid])
    approved = odoo("g2p.beneficiary.list", "search_count",
                    [["program_id", "=", pid], ["list_stage", "=", "enrollment"],
                     ["workflow_approval_status", "=", "APPROVED"]])
    if not approved:
        odoo("g2p.program.definition", "action_rpcms_approve_eligibility", [pid])
    p = prog(["rpcms_eligible_count", "rpcms_result_count"])
    say(code, f"eligibility approved: {p['rpcms_eligible_count']} of {p['rpcms_result_count']}")

    cycles = odoo("g2p.disbursement.cycle", "search_read", [["program_id", "=", pid]],
                  fields=["rpcms_name", "rpcms_state", "rpcms_entitlement_count"])
    cycle = next((c for c in cycles if c["rpcms_name"] == "2026-11"), None)
    if not cycle:
        cid = odoo("g2p.disbursement.cycle", "create", {
            "program_id": pid, "rpcms_name": "2026-11",
            "disbursement_schedule_date": "2026-11-01", "rpcms_end_date": "2026-11-30"})
        cycle = {"id": cid, "rpcms_state": "draft", "rpcms_entitlement_count": 0}
        say(code, "cycle 2026-11 created")
    if cycle["rpcms_state"] == "draft":
        odoo("g2p.disbursement.cycle", "action_rpcms_activate", [cycle["id"]])
    if not cycle["rpcms_entitlement_count"]:
        odoo("g2p.disbursement.cycle", "action_rpcms_assign", [cycle["id"]])

        def assigned():
            odoo("g2p.disbursement.cycle", "action_rpcms_refresh", [cycle["id"]])
            return odoo("g2p.disbursement.cycle", "read", [cycle["id"]],
                        fields=["rpcms_entitlement_count"])[0]["rpcms_entitlement_count"]
        wait_until(assigned, "PBMS entitlements")
    # Ask PBMS for the currency rather than printing UGX: it is configurable
    # there (PBMS > Master Data > RPCMS Settings) and a seed that hard-coded it
    # would caption Kenyan figures as Ugandan.
    c = odoo("g2p.disbursement.cycle", "read", [cycle["id"]],
             fields=["rpcms_entitlement_count", "rpcms_entitlement_total",
                     "rpcms_currency"])[0]
    say(code, f"cycle 2026-11 active: {c['rpcms_entitlement_count']} entitlements, "
        f"{c['rpcms_currency']} {c['rpcms_entitlement_total']:,.0f}")


async def main():
    engine = create_async_engine(REGISTRY_DSN)
    Session = async_sessionmaker(engine, expire_on_commit=False, class_=AsyncSession)
    values = await geo_values()
    if "UG-WN-YUM-BDB" not in values:
        sys.exit("Master Data has no locations: run ./run.sh seed-master-data first.")

    print("==> registry partners")
    await seed_partners(Session, values)
    print("==> PBMS: locations from Master Data")
    odoo("g2p.refugee.location", "rpcms_sync_from_master_data")
    for spec in PROGRAMMES:
        print(f"==> {spec['code']}")
        pid = seed_programme(spec)
        await seed_households(Session, values, spec["code"], spec["partners"][0])
        if spec["complete"]:
            complete_programme(pid, spec["code"])
    print("==> households waiting to be assigned")
    await seed_unassigned(Session, values)
    odoo("g2p.program.definition", "rpcms_publish_to_master_data")
    await engine.dispose()
    print("==> done")


if __name__ == "__main__":
    asyncio.run(main())
