#!/usr/bin/env python3
"""RPCMS demo dataset. IDEMPOTENT and NON-DESTRUCTIVE.

    ./run.sh demo-seed

Runs inside the registry image (the extension's models and the mocked
ProGres / URSB / NGO Bureau connectors are installed there) and drives PBMS
over JSON-RPC through the same standard steps a programme officer takes in
PBMS: the rule tabs, Enrolment Cycles, Disbursement Cycles and Approvals.

ALL PEOPLE AND ORGANISATIONS ARE FICTIONAL. It only inserts what is missing:
a record that already exists - including one typed in by hand - is left as is.

  Registry partners (from mocks/data/ngo_partners.json, those with _demo_seed)
    PRT-412900  West Nile Relief Partners  validated              -> ready, linked
    PRT-318742  Nile Hope Uganda           compliant, pending     -> validate live
    PRT-988001  Yumbe Livelihoods Trust    not compliant          -> reject live
  PBMS programmes (addon g2p_refugee_programme)
    PRG-2026-001  Bidibidi Cash for Food 2026     complete: enrolment list approved,
                                                  November 2026 disbursement cycle
                                                  approved, open for distribution
    PRG-2026-002  Adjumani Shelter Support 2026   no partner yet, 6 households,
                                                  ready for Enrolment Cycles
    PRG-2026-003  Bidibidi School Support 2026    3 PRG-2026-001 households too
    PRG-2026-004  Bidibidi Elderly Support 2026   2 PRG-2026-001 households too
    PRG-2026-005  Yumbe Emergency Food 2026       empty: cash for food again, so
                                                  a PRG-2026-001 household is
                                                  refused (same benefit twice)
"""

import asyncio
import json
import os
import sys
import time
import urllib.request
from datetime import date, datetime, timezone

from sqlalchemy import or_, select, text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from openg2p_registry_refugee_extension.assignment.models import (
    EnrolmentStatus,
    G2PRpcmsProgrammeEnrolment,
)
from openg2p_registry_refugee_extension.connectors.factory import get_connector
from openg2p_registry_refugee_extension.register_domain.models import (
    G2PRegisterHouseholdMember,
    G2PRegisterNGOPartner,
    G2PRegisterRefugeeHousehold,
)
from openg2p_registry_refugee_extension.register_domain.services.household_ids import (
    SEQUENCE as HOUSEHOLD_SEQUENCE,
    format_household_id,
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

# `partners` is a LIST because one programme is routinely served by several,
# each in its own zone. Since 8 Dec 2026 nobody assigns a household to a
# partner: a household is served by the partner linked to its programme who
# works in its ZONE, and since 10 Dec 2026 only ONE partner may work in a zone,
# across all programmes. PRG-2026-001's partners work in Bidibidi Zone 1
# (PRT-412900) and Zone 5 (PRT-812045); its households in other zones are
# served by nobody yet.
# PRG-2026-002 starts with no partner at all - a programme may take households
# before anyone serves them - and the free partner Kiryandongo Community Aid,
# registered live in Pagirinya Block A and linked in PBMS, then serves the
# Block A households without anything being reassigned.
#
# `donor` is who funds the programme, through an AMP record. `total` is the
# amount allocated to the programme from that record. Since 8 Dec 2026 one
# record may fund several programmes, each taking a share; the demo still gives
# each programme its own record, committing exactly its allocation, so the two
# donors read separately on the AMP screen.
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
     "partners": [], "complete": False},
    # SEVERAL PROGRAMMES PER HOUSEHOLD (8 Dec 2026). A household may be in any
    # number - never two of the same benefit type whose dates overlap. 003 and
    # 004 take some of PRG-2026-001's households as well (ALSO_ENROLLED below);
    # 005 is a second cash-for-food programme in the same year, left empty, so
    # enrolling a PRG-2026-001 household in it shows the refusal live.
    {"code": "PRG-2026-003", "description": "Bidibidi School Support 2026",
     "start": "2026-01-01", "end": "2026-12-31", "benefit_type": "EDUCATION_SUPPORT",
     "amount": 80000, "total": 2000000, "targets": ["UG-WN-YUM-BDB"],
     "donor": "West Nile Education Fund",
     "rules": [("number_of_children", ">=", 1, "Has a child under 18")],
     "partners": ["PRT-412900"], "complete": False},
    {"code": "PRG-2026-004", "description": "Bidibidi Elderly Support 2026",
     "start": "2026-01-01", "end": "2026-12-31", "benefit_type": "ELDERLY_SUPPORT",
     "amount": 100000, "total": 2000000, "targets": ["UG-WN-YUM-BDB"],
     "donor": "Elder Care Trust",
     "rules": [("number_of_elderly_members", ">=", 1, "Has a member aged 60+")],
     "partners": ["PRT-812045"], "complete": False},
    {"code": "PRG-2026-005", "description": "Yumbe Emergency Food 2026",
     "start": "2026-07-01", "end": "2027-06-30", "benefit_type": "CASH_FOR_FOOD",
     "amount": 120000, "total": 3000000, "targets": ["UG-WN-YUM"],
     "donor": "Nile Basin Food Relief",
     "partners": [], "complete": False},
]

# Households already in PRG-2026-001 (cash for food) that are ALSO in these:
# children for school support, a member aged 60+ for the elderly pension.
ALSO_ENROLLED = {
    "PRG-2026-003": ["UGA-00500001", "UGA-00500003", "UGA-00500005"],
    "PRG-2026-004": ["UGA-00500002", "UGA-00500006"],
}

# REGISTERED, UNDER NO PROGRAMME YET - the pool the Assign households screen
# works over, and what a CSV import leaves behind now that the programme is
# not in the file.
#
# EVERY ONE HAS A FULL ADDRESS, down to the zone (8 Dec 2026). Until then some
# were recorded only at Bidibidi or Yumbe, on purpose, to show a filter finding
# households recorded coarsely. That is now refused at registration: who serves
# a household follows from its zone, so a household without one could be
# served by nobody. Records seeded before the rule are moved to these zones the
# next time the seed runs (see `seed_household`).
UNASSIGNED = [
    ("UGA-00500015", "UG-WN-YUM-BDB-Z1", "Josephine Anek:F:41:HEAD:UGA-00500015|Okello Opio:M:44:SPOUSE:UGA-00511501|Brenda Aber:F:16:CHILD:UGA-00511502|Denis Ocen:M:11:CHILD:UGA-00511503"),
    ("UGA-00500016", "UG-WN-YUM-BDB-Z1", "Santo Draru:M:35:HEAD:UGA-00500016|Winnie Candiru:F:30:SPOUSE:UGA-00511601|Gift Ayikoru:F:4:CHILD:UGA-00511602"),
    ("UGA-00500017", "UG-WN-YUM-BDB-Z2", "Florence Ajok:F:52:HEAD:UGA-00500017|Patrick Oyet:M:21:CHILD:UGA-00511701|Immaculate Lamwaka:F:18:CHILD:UGA-00511702|Bosco Komakech:M:13:CHILD:UGA-00511703"),
    ("UGA-00500018", "UG-WN-YUM-BDB-Z2", "Alfred Ssentongo:M:67:HEAD:UGA-00500018|Jane Nakato:F:63:SPOUSE:UGA-00511801"),
    ("UGA-00500019", "UG-WN-YUM-BDB-Z4", "Rehema Namara:F:27:HEAD:UGA-00500019|Shafik Mugisha:M:6:CHILD:UGA-00511901|Zainab Namara:F:2:CHILD:UGA-00511902"),
    ("UGA-00500020", "UG-WN-YUM-BDB-Z1", "Christine Adoch:F:33:HEAD:UGA-00500020|Morris Oryema:M:37:SPOUSE:UGA-00512001|Trevor Oryema:M:8:CHILD:UGA-00512002|Mercy Akidi:F:5:CHILD:UGA-00512003"),
    ("UGA-00500021", "UG-WN-YUM-BDB-Z3", "Hassan Abdallah:M:48:HEAD:UGA-00500021|Fatuma Hassan:F:44:SPOUSE:UGA-00512101|Amina Hassan:F:19:CHILD:UGA-00512102|Yusuf Hassan:M:15:CHILD:UGA-00512103|Nasra Hassan:F:12:CHILD:UGA-00512104"),
    ("UGA-00500022", "UG-WN-YUM-BDB-Z5", "Beatrice Atim:F:72:HEAD:UGA-00500022|Simon Odong:M:40:CHILD:UGA-00512201"),
    ("UGA-00500023", "UG-WN-YUM-BDB-Z2", "Godfrey Aliker:M:29:HEAD:UGA-00500023|Harriet Lalam:F:26:SPOUSE:UGA-00512301|Baby Aliker:F:1:CHILD:UGA-00512302"),
    ("UGA-00500024", "UG-WN-YUM-BDB-Z4", "Sylvia Kebirungi:F:38:HEAD:UGA-00500024|Edgar Tumwine:M:17:CHILD:UGA-00512401|Pearl Kebirungi:F:14:CHILD:UGA-00512402|Arnold Tumwine:M:9:CHILD:UGA-00512403"),
]

# head's progres id, zone code, members "name:sex:age:relationship:progres id|..."
# Every member has their own fictional ProGres ID (8 Dec 2026): the head's is
# the household's, the others are UGA-0051<household><n>. All of them are in
# mocks/data/progres_individuals.json, so the mock authenticates them.
HOUSEHOLDS = {
    "PRG-2026-001": [
        ("UGA-00500001", "UG-WN-YUM-BDB-Z3", "Mary Poni:F:38:HEAD:UGA-00500001|James Lado:M:41:SPOUSE:UGA-00510101|Rose Kiden:F:15:CHILD:UGA-00510102|John Wani:M:12:CHILD:UGA-00510103|Sarah Ajonye:F:9:CHILD:UGA-00510104|David Jada:M:6:CHILD:UGA-00510105|Esther Gune:F:2:CHILD:UGA-00510106"),
        ("UGA-00500002", "UG-WN-YUM-BDB-Z3", "Paul Taban:M:45:HEAD:UGA-00500002|Betty Akello:F:39:SPOUSE:UGA-00510201|Peter Loku:M:17:CHILD:UGA-00510202|Lucy Keji:F:13:CHILD:UGA-00510203|Simon Lemi:M:8:CHILD:UGA-00510204|Anna Juan:F:70:PARENT:UGA-00510205"),
        ("UGA-00500003", "UG-WN-YUM-BDB-Z1", "Agnes Yangi:F:33:HEAD:UGA-00500003|Martin Kenyi:M:14:CHILD:UGA-00510301|Joy Achan:F:11:CHILD:UGA-00510302|Daniel Modi:M:7:CHILD:UGA-00510303|Grace Sunday:F:4:CHILD:UGA-00510304"),
        ("UGA-00500004", "UG-WN-YUM-BDB-Z4", "Moses Lomoro:M:52:HEAD:UGA-00500004|Rebecca Ayaa:F:47:SPOUSE:UGA-00510401|Charles Ladu:M:19:CHILD:UGA-00510402|Viola Poni:F:16:CHILD:UGA-00510403|Isaac Gala:M:10:CHILD:UGA-00510404"),
        ("UGA-00500005", "UG-WN-YUM-BDB-Z2", "Helen Jore:F:29:HEAD:UGA-00500005|Robert Soro:M:31:SPOUSE:UGA-00510501|Alice Mogga:F:6:CHILD:UGA-00510502|Samuel Wani:M:3:CHILD:UGA-00510503"),
        ("UGA-00500006", "UG-WN-YUM-BDB-Z5", "Joseph Aloro:M:60:HEAD:UGA-00500006|Margaret Ikwe:F:55:SPOUSE:UGA-00510601|Stella Lagu:F:24:CHILD:UGA-00510602"),
        ("UGA-00500007", "UG-WN-YUM-BDB-Z1", "Night Asha:F:22:HEAD:UGA-00500007|Brian Juma:M:1:CHILD:UGA-00510701"),
        ("UGA-00500008", "UG-WN-YUM-BDB-Z2", "Emmanuel Tombe:M:36:HEAD:UGA-00500008|Christine Dawa:F:34:SPOUSE:UGA-00510801|Patrick Lasu:M:12:CHILD:UGA-00510802|Mercy Ojja:F:9:CHILD:UGA-00510803|Henry Kose:M:5:CHILD:UGA-00510804|Florence Nyoka:F:2:CHILD:UGA-00510805"),
    ],
    "PRG-2026-002": [
        ("UGA-00500009", "UG-WN-ADJ-PAG-BA", "Deng Garang:M:44:HEAD:UGA-00500009|Achol Deng:F:40:SPOUSE:UGA-00510901|Mabior Deng:M:18:CHILD:UGA-00510902|Nyandeng Deng:F:15:CHILD:UGA-00510903|Kuol Deng:M:12:CHILD:UGA-00510904|Ayen Deng:F:9:CHILD:UGA-00510905|Majok Deng:M:6:CHILD:UGA-00510906|Abuk Deng:F:3:CHILD:UGA-00510907"),
        ("UGA-00500010", "UG-WN-ADJ-PAG-BB", "Nyibol Akech:F:36:HEAD:UGA-00500010|Chol Akech:M:14:CHILD:UGA-00511001|Adut Akech:F:11:CHILD:UGA-00511002|Bol Akech:M:8:CHILD:UGA-00511003|Ajak Akech:F:5:CHILD:UGA-00511004"),
        ("UGA-00500011", "UG-WN-ADJ-NYU-BA", "Lual Makuei:M:39:HEAD:UGA-00500011|Akuol Lual:F:35:SPOUSE:UGA-00511101|Garang Lual:M:7:CHILD:UGA-00511102|Aluel Lual:F:4:CHILD:UGA-00511103"),
        ("UGA-00500012", "UG-WN-ADJ-NYU-BB", "Rebecca Nyandit:F:58:HEAD:UGA-00500012|Peter Kuol:M:30:CHILD:UGA-00511201|Mary Ajok:F:26:CHILD:UGA-00511202"),
        ("UGA-00500013", "UG-WN-ADJ-NYU-BC", "Ater Mading:M:47:HEAD:UGA-00500013|Nyakuoth Ater:F:43:SPOUSE:UGA-00511301|Thon Ater:M:20:CHILD:UGA-00511302|Akon Ater:F:16:CHILD:UGA-00511303|Mayen Ater:M:12:CHILD:UGA-00511304|Achan Mading:F:70:PARENT:UGA-00511305"),
        ("UGA-00500014", "UG-WN-ADJ-PAG-BA", "Awut Bior:F:24:HEAD:UGA-00500014|Kur Bior:M:2:CHILD:UGA-00511401"),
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
                if move_to_zone(existing, values, area, "operating_zones"):
                    say("partner", ref, "moved to its zone", area)
                if await move_out_of_shared_zone(s, existing, values, ref, area):
                    say("partner", ref, "moved out of a shared zone to", area)
                await s.commit()
                say("partner", ref, "exists -", existing.organisation_name,
                    existing.validation_status, existing.mou_status)
                continue
            holder = await zone_holder(s, area)
            if holder:
                # One partner per zone (10 Dec 2026). The seed writes rows
                # directly, past the registry's own check, so it asks here.
                say("partner", ref, "NOT loaded -", area, "already has", holder)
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


# Seeded partners that USED TO share a zone, and the zone each was in. Before
# 10 Dec 2026 two partners could work in one zone; now only one may. A seeded
# partner still where the old seed put it is moved to its new zone; one an
# operator has moved since is left alone.
LEFT_SHARED_ZONE = {"PRT-812045": "UG-WN-YUM-BDB-Z1"}


async def zone_holder(s, zone):
    """'Name (REF)' of the partner already working in `zone`, or None. The
    same rule as the registry's zone_holders: ACTIVE, and not REJECTED."""
    row = (await s.execute(text(
        "select organisation_name, functional_record_id from g2p_register_ngo_partners "
        "where record_status = 'ACTIVE' and coalesce(validation_status, 'PENDING') "
        "<> 'REJECTED' and :zone in (geo_lowest_level_value_id, operating_zones) "
        "limit 1"), {"zone": zone})).first()
    return f"{row[0]} ({row[1]})" if row else None


async def move_out_of_shared_zone(s, record, values, ref, code) -> bool:
    old = LEFT_SHARED_ZONE.get(ref)
    if (not old or record.created_by != SEEDER or code == old
            or record.geo_lowest_level_value_id != old):
        return False
    if await zone_holder(s, code):
        say("partner", ref, "left in", old, "-", code, "is taken")
        return False
    ch = chain(values, code)
    if not ch:
        return False
    lv = {c["level"]: c["code"] for c in ch}
    record.operating_region = lv.get("region")
    record.operating_districts = lv.get("district")
    record.operating_settlements = lv.get("settlement")
    record.operating_zones = lv.get("zone")
    record.geo_lowest_level_value_id = code
    record.geo_code_hierarchy_json = hierarchy(ch)
    return True


def move_to_zone(record, values, code, zone_column) -> bool:
    """Give a record THE SEED made before 8 Dec 2026 its full address.

    Partners and households were then seeded at a region, district or
    settlement; the rule is now a zone (register_domain/services/
    full_address.py). Only a seeded record whose address stops short of a zone
    is touched: anything an operator registered or corrected is left alone.
    """
    ch = chain(values, code)
    if (record.created_by != SEEDER or not ch or ch[-1]["level"] != "zone"
            or getattr(record, zone_column, None) == record.geo_lowest_level_value_id):
        return False
    lv = {c["level"]: c["code"] for c in ch}
    if zone_column == "zone":
        record.region, record.district = lv.get("region"), lv.get("district")
        record.settlement, record.zone = lv.get("settlement"), lv.get("zone")
    else:
        record.operating_region = lv.get("region")
        record.operating_districts = lv.get("district")
        record.operating_settlements = lv.get("settlement")
        record.operating_zones = lv.get("zone")
    record.geo_lowest_level_value_id = code
    record.geo_code_hierarchy_json = hierarchy(ch)
    return True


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
    for head_id, zone, spec in HOUSEHOLDS.get(code, []):
        await seed_household(Session, values, head_id, zone, spec, code, partner)
    for head_id in ALSO_ENROLLED.get(code, []):
        async with Session() as s:
            hh = await s.scalar(select(G2PRegisterRefugeeHousehold).where(
                G2PRegisterRefugeeHousehold.progres_id == head_id))
            if hh is None:
                say("household", head_id, "not found - not enrolled in", code)
                continue
            if await enrol(s, hh, code):
                await s.commit()
                say("household", hh.functional_record_id, "also enrolled in", code)


async def enrol(s, hh, code) -> bool:
    """Enrol a household in a programme, as the Assign households screen does:
    an enrolment row, and the record's read-only list of its programmes. False
    if it is - or ever was - in it: a withdrawal made on the screen is not
    undone by seeding again. The seed's own data never gives one benefit twice."""
    rows = (await s.execute(select(G2PRpcmsProgrammeEnrolment.programme_code,
                                   G2PRpcmsProgrammeEnrolment.status).where(
        G2PRpcmsProgrammeEnrolment.internal_record_id == hh.internal_record_id))).all()
    if any(c == code for c, _ in rows):
        return False
    held = [c for c, status in rows if status == EnrolmentStatus.ACTIVE]
    s.add(G2PRpcmsProgrammeEnrolment(
        internal_record_id=hh.internal_record_id, progres_id=hh.progres_id,
        programme_code=code, status=EnrolmentStatus.ACTIVE,
        enrolled_by=SEEDER, enrolled_at=utcnow()))
    hh.programmes = ", ".join(sorted([*held, code]))
    s.add(hh)
    return True


async def seed_unassigned(Session, values):
    """Registered households with no programme.

    Exactly what an approved CSV import leaves behind: real households, in the
    register, authenticated by ProGres, waiting for OPM to choose their
    programme. Without these the Assign households screen opens on an empty
    list and there is nothing to demonstrate.
    """
    for head_id, place, spec in UNASSIGNED:
        # The point of these: nobody has decided yet.
        await seed_household(Session, values, head_id, place, spec, None, None)


async def _issue_household_id(session) -> str:
    """HH-<year>-<number> from the same sequence the intake hook uses."""
    await session.execute(text(f"create sequence if not exists {HOUSEHOLD_SEQUENCE}"))
    number = (await session.execute(
        text(f"select nextval('{HOUSEHOLD_SEQUENCE}')"))).scalar_one()
    return format_household_id(number)


async def seed_household(Session, values, head_id, place, spec, code, partner):
    """One household, as an approved registration would leave it.

    EVERY MEMBER HAS THEIR OWN PROGRES ID (8 Dec 2026), the fifth field of each
    person in the spec, and each is authenticated, as the intake hook does. A
    person ProGres refuses is left out, as an import leaves them out; a refused
    head means no household. The household is issued its own reference,
    HH-<year>-<number>, and carries its head's ProGres ID.

    Already there if a household carries this head's ID - including one seeded
    before 8 Dec 2026, whose reference IS that ID. One the seed itself made
    before the full-address rule is moved to its zone (see full_address.py).
    """
    progres = get_connector("progres")
    async with Session() as s:
        existing = await s.scalar(select(G2PRegisterRefugeeHousehold).where(
            or_(G2PRegisterRefugeeHousehold.progres_id == head_id,
                G2PRegisterRefugeeHousehold.functional_record_id == head_id)))
        if existing:
            changed = move_to_zone(existing, values, place, "zone")
            if changed:
                say("household", existing.functional_record_id, "moved to its zone", place)
            # One seeded before 8 Dec 2026 carries its programme in the old
            # column; enrol it, so it does not depend on the registry's own
            # backfill having run first.
            if code and await enrol(s, existing, code):
                changed = True
                say("household", existing.functional_record_id, "enrolled in", code)
            if changed:
                await s.commit()
            return
        members = []
        for part in spec.split("|"):
            n, sex, age, rel, pid = part.split(":")
            auth = await progres.authenticate(pid, b"face")
            if auth.outcome != "YES":
                say("member", pid, n, "NOT authenticated by ProGres - left out")
                if rel == "HEAD":
                    break
                continue
            members.append({"member_name": n, "sex": "FEMALE" if sex == "F" else "MALE",
                            "age": int(age), "relationship_to_head": rel,
                            "individual_progres_id": pid,
                            "last_auth_outcome": auth.outcome,
                            "last_auth_reference": auth.reference,
                            "last_auth_at": (naive(auth.authenticated_at).date()
                                             if auth.authenticated_at else None)})
        head = next((m for m in members if m["relationship_to_head"] == "HEAD"), None)
        if head is None:
            say("household", head_id, "head NOT authenticated by ProGres - skipped")
            return
        ch = chain(values, place)
        lv = {c["level"]: c["code"] for c in ch}
        now = utcnow()
        hh = G2PRegisterRefugeeHousehold(
            functional_record_id=await _issue_household_id(s), progres_id=head_id,
            household_size=len(members),
            number_of_children=sum(m["age"] < 18 for m in members),
            number_of_female_members=sum(m["sex"] == "FEMALE" for m in members),
            number_of_male_members=sum(m["sex"] == "MALE" for m in members),
            number_of_elderly_members=sum(m["age"] >= 60 for m in members),
            number_of_adult_members=sum(m["age"] >= 18 for m in members),
            region=lv.get("region"), district=lv.get("district"),
            settlement=lv.get("settlement"), zone=lv.get("zone"),
            geo_lowest_level_value_id=place, geo_code_hierarchy_json=hierarchy(ch),
            registered_by_partner=partner,
            last_auth_outcome=head["last_auth_outcome"],
            last_auth_reference=head["last_auth_reference"],
            last_auth_at=head["last_auth_at"] or now.date(),
            created_by=SEEDER, created_at=now, last_approved_at=now,
            last_approved_by=SEEDER, record_status="ACTIVE")
        s.add(hh)
        await s.flush()
        for m in members:
            s.add(G2PRegisterHouseholdMember(
                link_internal_record_id=hh.internal_record_id, household_progres_id=head_id,
                created_by=SEEDER, created_at=now, last_approved_at=now,
                last_approved_by=SEEDER, record_status="ACTIVE", **m))
        if code:
            await enrol(s, hh, code)
        await s.commit()
        say("household", hh.functional_record_id, head_id,
            code or f"at {place} unassigned", f"size {len(members)}")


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

    An existing programme keeps the record it already has: re-seeding must not
    create a second commitment for money that was committed once. Otherwise a
    record from the same donor with enough left for this programme's share is
    reused (one record may fund several programmes since 8 Dec 2026), and only
    failing that is a new one created, committing exactly the share.
    """
    if pid:
        linked = odoo("g2p.program.definition", "read", [pid],
                      fields=["rpcms_amp_record_id"])[0]["rpcms_amp_record_id"]
        if linked:
            return linked[0]
    free = odoo("g2p.amp.record", "search",
                [["donor_name", "=", spec["donor"]], ["is_available", "=", True],
                 ["amount_available", ">=", float(spec["total"])],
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


def seed_eligibility_rules(pid, code, rules):
    """A new programme's own rules, in PBMS's Eligibility Rules tab.

    PBMS gave the programme rule 1 (the households assigned to it, locked) and
    a default rule 2 (household size at least 5). A programme with its own
    rules replaces the default with them, each narrowing rule 1 (INTERSECT),
    as an officer would in the tab: a household field, a comparison and a
    number, from which PBMS writes the domain and the rule's plain name
    (18 Dec 2026). Only done when the programme is created: a re-seed never
    touches rules an officer may have changed since.
    """
    Rule = "g2p.eligibility.rule.definition"
    default = odoo(Rule, "search", [["program_id", "=", pid], ["mnemonic", "=", f"{code}-SIZE"]])
    if default:
        odoo(Rule, "unlink", default)
    for n, (field, op, value, note) in enumerate(rules, start=2):
        odoo(Rule, "create", {
            "program_id": pid, "mnemonic": f"{code}-R{n}", "rule_number": n,
            "target_registry": "refugee_household", "set_operator": "INTERSECT",
            "rpcms_field": field, "rpcms_operator": op, "rpcms_value": value})
        say(code, f"eligibility rule {n}: {note}")


def seed_amount(pid, code, amount):
    """The amount each household receives: the quantity of the programme's
    entitlement rule (PBMS's Entitlement Rules tab). PBMS creates that rule at
    0; the seed fills it in once and never overwrites an amount already set."""
    Ent = "g2p.entitlement.rule.definition"
    rule = odoo(Ent, "search_read", [["program_id", "=", pid]],
                fields=["quantity"], order="id", limit=1)
    if not rule:
        raise RuntimeError(f"PBMS made no entitlement rule for {code}")
    if not rule[0]["quantity"]:
        odoo(Ent, "write", [rule[0]["id"]], {"quantity": float(amount)})
        say(code, f"amount {amount:,} per household (entitlement rule)")


def seed_programme(spec):
    code = spec["code"]
    locs = {l["code"]: l["id"] for l in odoo("g2p.refugee.location", "search_read", [], fields=["code"])}
    found = odoo("g2p.program.definition", "search", [["program_mnemonic", "=", code]])
    amp_id = seed_amp_record(spec, found[0] if found else None)
    vals = {"description": spec["description"], "rpcms_start_date": spec["start"],
            "rpcms_end_date": spec["end"], "rpcms_benefit_type": spec["benefit_type"],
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
            "enrollment_frequency": "OnDemand", "disbursement_frequency": "OnDemand",
            **vals})
        say("programme", code, "created in PBMS")
        if spec.get("rules"):
            seed_eligibility_rules(pid, code, spec["rules"])
    seed_amount(pid, code, spec["amount"])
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


LISTS = "g2p.beneficiary.list"
LIST_FIELDS = ["workflow_approval_status", "eligibility_process_status", "rpcms_collected"]


def latest_list(domain):
    got = odoo(LISTS, "search_read", domain, fields=LIST_FIELDS, order="id desc", limit=1)
    return got[0] if got else None


def approve_when_ready(list_id, what):
    """Wait for PBMS's worker to finish the list and for RPCMS to read it back
    (a cron, every minute), then approve it in PBMS's Approvals, stage by
    stage, as the approver would."""
    def ready():
        lst = odoo(LISTS, "read", [list_id], fields=LIST_FIELDS)[0]
        if lst["eligibility_process_status"] == "failed":
            raise RuntimeError(f"PBMS failed to compute the {what}")
        return lst["eligibility_process_status"] == "complete" and lst["rpcms_collected"]
    wait_until(ready, f"PBMS to compute the {what}")
    for _ in range(5):
        status = odoo(LISTS, "read", [list_id], fields=LIST_FIELDS)[0]["workflow_approval_status"]
        if status != "PENDING":
            break
        odoo(LISTS, "action_approve_stage", [list_id], reason="Seeded: OPM approval")
    if status != "APPROVED":
        raise RuntimeError(f"the {what} ended {status}, not APPROVED")


def run_wizard(model, pid, vals):
    """PBMS's Create New Cycle dialog, opened from the programme."""
    ctx = {"default_program_id": pid}
    wid = odoo(model, "create", {"program_id": pid, **vals}, context=ctx)
    odoo(model, "action_confirm", [wid], context=ctx)


def complete_programme(pid, code):
    """Take a programme to "open for distribution" the way an officer does on
    play.openg2p.org: Enrolment Cycles > Create New Cycle > a list (PBMS checks
    eligibility) > Approvals; then Disbursement Cycles > Create New Cycle > a
    list (PBMS computes entitlements) > Approvals. Safe to re-run: each step is
    skipped once done."""
    enrolled = odoo(LISTS, "search_count",
                    [["program_id", "=", pid], ["list_stage", "=", "enrollment"],
                     ["workflow_approval_status", "=", "APPROVED"]])
    if not enrolled:
        Cycle = "g2p.enrollment.cycle"
        latest = lambda: odoo(Cycle, "search_read", [["program_id", "=", pid]],  # noqa: E731
                              fields=["cycle_name", "cycle_approved"], order="id desc", limit=1)
        cycle = latest()
        if not cycle or cycle[0]["cycle_approved"]:
            run_wizard("g2p.enrollment.cycle.create.wizard", pid, {})
            cycle = latest()
            say(code, f"enrolment {cycle[0]['cycle_name']} created")
        cycle = cycle[0]
        lst = latest_list([["enrollment_cycle_id", "=", cycle["id"]]])
        if not lst or lst["workflow_approval_status"] == "REJECTED":
            lid = odoo(LISTS, "create", {"enrollment_cycle_id": cycle["id"],
                                         "list_stage": "enrollment"})
            say(code, "enrolment list sent to PBMS")
        else:
            lid = lst["id"]
        approve_when_ready(lid, "enrolment list")
    p = odoo("g2p.program.definition", "read", [pid],
             fields=["rpcms_eligible_count", "rpcms_result_count"])[0]
    say(code, f"enrolment approved: {p['rpcms_eligible_count']} of "
        f"{p['rpcms_result_count']} households eligible")

    Cycle = "g2p.disbursement.cycle"
    find = lambda: odoo(Cycle, "search_read",  # noqa: E731
                        [["program_id", "=", pid], ["disbursement_schedule_date", "=", "2026-11-01"]],
                        fields=["cycle_name", "rpcms_state"], limit=1)
    cycle = find()
    if not cycle:
        run_wizard("g2p.disbursement.cycle.create.wizard", pid,
                   {"disbursement_schedule_date": "2026-11-01", "rpcms_end_date": "2026-11-30"})
        cycle = find()
        say(code, f"disbursement {cycle[0]['cycle_name']} created (1 to 30 Nov 2026)")
    cycle = cycle[0]
    if cycle["rpcms_state"] == "draft":
        lst = latest_list([["disbursement_cycle_id", "=", cycle["id"]]])
        if not lst or lst["workflow_approval_status"] == "REJECTED":
            lid = odoo(LISTS, "create", {"disbursement_cycle_id": cycle["id"],
                                         "list_stage": "disbursement",
                                         "disbursement_schedule_date": "2026-11-01"})
            say(code, "disbursement list sent to PBMS")
        else:
            lid = lst["id"]
        approve_when_ready(lid, "disbursement list")
    # Ask PBMS for the currency rather than printing UGX: it is configurable
    # there (PBMS > Master Data > RPCMS Settings) and a seed that hard-coded it
    # would caption Kenyan figures as Ugandan.
    c = odoo(Cycle, "read", [cycle["id"]],
             fields=["cycle_name", "rpcms_state", "rpcms_entitlement_count",
                     "rpcms_entitlement_total", "rpcms_currency"])[0]
    if c["rpcms_state"] != "active":
        raise RuntimeError(f"{code} {c['cycle_name']} is {c['rpcms_state']}, not open for distribution")
    say(code, f"{c['cycle_name']} open for distribution: {c['rpcms_entitlement_count']} "
        f"entitlements, {c['rpcms_currency']} {c['rpcms_entitlement_total']:,.0f}")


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
        # "Registered by" only records who registered them; it decides nothing.
        await seed_households(Session, values, spec["code"],
                              spec["partners"][0] if spec["partners"] else None)
        if spec["complete"]:
            complete_programme(pid, spec["code"])
    print("==> households in no programme yet")
    await seed_unassigned(Session, values)
    odoo("g2p.program.definition", "rpcms_publish_to_master_data")
    await engine.dispose()
    print("==> done")


if __name__ == "__main__":
    asyncio.run(main())
