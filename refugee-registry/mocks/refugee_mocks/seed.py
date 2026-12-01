"""Canned FICTIONAL data for the demo. No real person or organisation.

Every value here is invented. The households, partners, permits, funding
records and references below do not correspond to any real refugee, NGO,
Ugandan registration, or AMP record.
"""

# --- ProGres v4: which IDs authenticate, and when their cards expire --------
PROGRES_HOUSEHOLDS = {
    "UGA-00423318": {"active": True, "id_expiry": "2026-10-31"},   # Mary Poni
    "UGA-00419907": {"active": True, "id_expiry": "2027-02-28"},   # the duplicate case
    "UGA-00431145": {"active": True, "id_expiry": "2027-06-30"},
    "UGA-00402277": {"active": False, "id_expiry": "2025-12-31"},  # inactive -> NO
}

# --- URSB: company registration -------------------------------------------
URSB_REGISTRATIONS = {
    "80020003318742": {
        "name": "Nile Hope Uganda",
        "status": "ACTIVE",
        "registered_on": "2015-04-12",
    },
    "80020004412900": {
        "name": "West Nile Relief Partners",
        "status": "ACTIVE",
        "registered_on": "2012-09-03",
    },
    # Not in the demo seed: free for registering a NEW partner live that passes.
    "80020007733105": {
        "name": "Kiryandongo Community Aid",
        "status": "ACTIVE",
        "registered_on": "2018-02-20",
    },
    "80020009988001": {
        "name": "Yumbe Livelihoods Trust",
        "status": "DISSOLVED",
        "registered_on": "2011-01-20",
    },
}

# --- NGO Bureau: operating permits ----------------------------------------
NGO_PERMITS = {
    "NGO/PMT/2025/4418": {
        "organisation": "Nile Hope Uganda",
        "status": "VALID",
        "expiry": "2027-12-31",
    },
    "NGO/PMT/2024/2210": {
        "organisation": "West Nile Relief Partners",
        "status": "VALID",
        "expiry": "2026-12-31",
    },
    "NGO/PMT/2025/5120": {
        "organisation": "Kiryandongo Community Aid",
        "status": "VALID",
        "expiry": "2028-03-31",
    },
    "NGO/PMT/2022/0907": {
        "organisation": "Yumbe Livelihoods Trust",
        "status": "EXPIRED",
        "expiry": "2025-06-30",
    },
}

# --- AMP: donor funding records -------------------------------------------
AMP_RECORDS = {
    "AMP-UG-2026-00731": {
        "donor": "West Nile Resilience Fund",
        "commitment_ugx": "1200000000.00",
        "disbursed_ugx": "300000000.00",
        "project_title": "Cash-for-Food, Bidibidi Zones 3-4",
    },
}

# --- UGPass: who may sign --------------------------------------------------
UGPASS_SIGNATORIES = {
    "opm.commissioner": "Commissioner for Refugees, OPM",
    "nhu.director": "Country Director, Nile Hope Uganda",
    "opm.settlement.commandant": "Settlement Commandant, Bidibidi",
}
UGPASS_ORGANISATIONS = {
    "OPM-DOR": "Office of the Prime Minister, Department of Refugees",
    "NHU": "Nile Hope Uganda",
}

# ---------------------------------------------------------------------------
# THE DATA FILES ARE THE SINGLE SOURCE OF TRUTH:
#
#   data/progres_individuals.json  which ProGres IDs authenticate
#   data/ngo_partners.json         which URSB registrations and NGO Bureau
#                                  permits exist, and what each answers
#
# Editing a file changes the mocks; the dicts above are only a fallback for a
# checkout where the file is missing. The files also tell a demo operator WHAT
# TO TYPE, which the mock APIs themselves cannot: the real services answer
# yes/no about one identifier and never list what they know.
# ---------------------------------------------------------------------------
import json as _json
import pathlib as _pathlib

_DATA_DIR = _pathlib.Path(__file__).resolve().parent.parent / "data"


def _load(name):
    path = _DATA_DIR / name
    if not path.is_file():
        return None
    try:
        return _json.loads(path.read_text())
    except Exception:
        return None


_FILE = _load("progres_individuals.json")

if _FILE:
    PROGRES_HOUSEHOLDS = {
        i["progres_id"]: {"active": i["active"], "id_expiry": i["id_expiry"]}
        for i in _FILE.get("individuals", [])
    }
    # What a demo operator needs on screen: which ID to use, and why.
    PROGRES_CATALOGUE = [
        {k: v for k, v in i.items() if not k.startswith("_") or k == "_note"}
        for i in _FILE.get("individuals", [])
    ]
else:
    PROGRES_CATALOGUE = [
        {"progres_id": k, "active": v["active"], "id_expiry": v["id_expiry"]}
        for k, v in PROGRES_HOUSEHOLDS.items()
    ]


_PARTNER_FILE = _load("ngo_partners.json")

if _PARTNER_FILE:
    _PARTNERS = _PARTNER_FILE.get("partners", [])
    URSB_REGISTRATIONS = {
        p["ursb_registration_no"]: {
            "name": p["name"],
            "status": p["ursb_status"],
            "registered_on": p.get("ursb_registered_on", ""),
        }
        for p in _PARTNERS
    }
    NGO_PERMITS = {
        p["ngo_bureau_permit_no"]: {
            "organisation": p["name"],
            "status": p["ngo_bureau_status"],
            "expiry": p["permit_expiry"],
        }
        for p in _PARTNERS
    }
    # What a demo operator needs on screen: which numbers to type, and why.
    # Everything except private bookkeeping: the notes, the demo profile and
    # _demo_seed are all meant for the operator and for scripts/demo_seed.py.
    PARTNER_CATALOGUE = [dict(p) for p in _PARTNERS]
else:
    PARTNER_CATALOGUE = [
        {"name": v["name"], "ursb_registration_no": k, "ursb_status": v["status"]}
        for k, v in URSB_REGISTRATIONS.items()
    ]
