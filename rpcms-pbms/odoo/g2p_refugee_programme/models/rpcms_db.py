"""Read-only access to the RPCMS registry, Master Data and PBMS's bg-task DB.

PBMS already reads the registry directly (the refugee_household adapter in the
celery worker). This addon does the same for what the back office needs to
SHOW and to CHECK: a partner's validation and MoU status, the households of a
programme, and the per-household results PBMS's worker wrote.

The one write is to Master Data: the list of active refugee programmes and the
partners linked to them, which the registry's household form offers as
dropdowns. PBMS owns programmes and partner links, so PBMS publishes them.

Connection strings come from the environment (docker-compose.pbms.yaml):

  RPCMS_REGISTRY_DSN     postgresql://registry_user:...@postgres:5432/refugee_registry
  RPCMS_MASTER_DATA_DSN  postgresql://master_data_user:...@postgres:5432/master_data
  RPCMS_BGTASK_DSN       postgresql://pbms_user:...@pbms-postgres:5432/pbms_bgtask
"""

import ast
import contextlib
import json
import os
import re
from datetime import date

import psycopg2
import psycopg2.extras

from odoo.exceptions import UserError

_DEFAULTS = {
    "RPCMS_REGISTRY_DSN": "postgresql://registry_user:functest123@postgres:5432/refugee_registry",
    "RPCMS_MASTER_DATA_DSN": "postgresql://master_data_user:functest123@postgres:5432/master_data",
    "RPCMS_BGTASK_DSN": "postgresql://pbms_user:pbmspass@pbms-postgres:5432/pbms_bgtask",
}
_NAMES = {
    "RPCMS_REGISTRY_DSN": "the RPCMS registry",
    "RPCMS_MASTER_DATA_DSN": "Master Data",
    "RPCMS_BGTASK_DSN": "the PBMS background-task database",
}

# What an eligibility rule may test, and how to say it.
RULE_FIELDS = [
    ("household_size", "Household size"),
    ("number_of_children", "Number of children (under 18)"),
    ("number_of_female_members", "Female members"),
    ("number_of_male_members", "Male members"),
    ("number_of_elderly_members", "Members aged 60+"),
    ("number_of_adult_members", "Adults (18+)"),
]

# WHO RECEIVES A PROGRAMME'S AID (10 Dec 2026).
#
# A programme is either for the WHOLE HOUSEHOLD - cash for food, shelter
# support: one amount per household, collected by the head - or for a GROUP of
# people in it - children, adults, the elderly: one amount PER ELIGIBLE PERSON,
# and each person is a distribution line of their own.
#
# For a group, PBMS works out the household's entitlement itself: the
# entitlement rule's multiplier is the household's count of that group, so a
# household with three children gets three times the amount. The count and the
# members picked for distribution must say the same thing, hence one table.
#
#   key -> (label, household count PBMS multiplies by, who is in the group)
RECIPIENTS = {
    "household": ("Whole household (the head collects)", None, None),
    "children": ("Children (under 18)", "number_of_children", lambda m: _age(m) < ADULT_AGE),
    "adults": ("Adults (18+)", "number_of_adult_members", lambda m: _age(m) >= ADULT_AGE),
    "female": ("Female members", "number_of_female_members", lambda m: m.get("sex") == "FEMALE"),
    "male": ("Male members", "number_of_male_members", lambda m: m.get("sex") == "MALE"),
    "elderly": ("Members aged 60+", "number_of_elderly_members",
                lambda m: _age(m) >= ELDERLY_AGE),
    "everyone": ("Every member", "household_size", lambda m: True),
}
RECIPIENT_CHOICES = [(k, v[0]) for k, v in RECIPIENTS.items()]
# The same ages as the registry's recompute_composition.
ADULT_AGE = 18
ELDERLY_AGE = 60
# A rule on one of these counts suggests the programme is for that group.
RULE_SUGGESTS = {v[1]: k for k, v in RECIPIENTS.items() if v[1] and k != "everyone"}


def _age(member):
    return member.get("age") or 0


def recipient_multiplier(group):
    """The household field PBMS multiplies the amount by; None = per household."""
    return RECIPIENTS.get(group or "household", RECIPIENTS["household"])[1]


def recipients(group, members):
    """Who in this household receives the aid: the members a distribution
    line is made for. For the whole household that is the head alone."""
    members = [m for m in members if m.get("individual_progres_id")]
    test = RECIPIENTS.get(group or "household", RECIPIENTS["household"])[2]
    if test is None:
        head = [m for m in members if m.get("relationship_to_head") == "HEAD"]
        return head[:1] or [m for m in members if _age(m) >= ADULT_AGE][:1]
    return [m for m in members if test(m)]


# HOW A GROUP'S AMOUNT IS GIVEN (22 Dec 2026).
#
#   each   to each of them: PBMS multiplies the amount by the household's count
#          of the group, and each person is a line of their own.
#   once   once per household that has at least one of them: no multiplier, the
#          entitlement rule's filter adds "count > 0", and the head collects.
#
# Nothing is stored for it: it is read back from PBMS's multiplier and filter
# (entitlement_terms / read_entitlement_terms), so older rules read as "each".
GIVEN_CHOICES = [("each", "To each of them"), ("once", "Once per household")]
_GROUP_BY_COUNT = {v[1]: k for k, v in RECIPIENTS.items() if v[1]}


def recipient_count_field(group, given="each"):
    """The household count PBMS multiplies by, or None for one amount."""
    return None if given == "once" else recipient_multiplier(group)


def line_group(group, given="each"):
    """Whose distribution lines to make: once per household, the head's."""
    return "household" if given == "once" else (group or "household")


def _leaves(domain):
    try:
        parsed = ast.literal_eval(domain or "[]")
    except (ValueError, SyntaxError):
        return None
    if not isinstance(parsed, (list, tuple)) or not all(
            isinstance(leaf, (list, tuple)) and len(leaf) == 3 for leaf in parsed):
        return None   # operators or anything else: not ours to rewrite
    return [tuple(leaf) for leaf in parsed]


def _is_once_leaf(leaf):
    return leaf[0] in _GROUP_BY_COUNT and leaf[1] == ">" and leaf[2] == 0


def entitlement_terms(code, group, given, domain=None):
    """(multiplier, pbms_domain) for a refugee entitlement rule.

    The programme's own condition (enrolled in it) is kept, with any other
    plain condition already on the rule; only the "count > 0" condition of
    "once per household" is added or taken away."""
    count = recipient_multiplier(group)
    kept = [leaf for leaf in (_leaves(domain) or []) if not _is_once_leaf(leaf)]
    if not any(leaf[0] == "enrolled_in" for leaf in kept):
        kept.insert(0, ("enrolled_in", "=", code))
    if count and given == "once":
        kept.append((count, ">", 0))
    return (count if given != "once" else None) or False, repr(kept)


def read_entitlement_terms(multiplier, domain):
    """(group, given) as an officer chose them, read from PBMS's fields."""
    if multiplier in _GROUP_BY_COUNT:
        return _GROUP_BY_COUNT[multiplier], "each"
    for leaf in _leaves(domain) or []:
        if _is_once_leaf(leaf):
            return _GROUP_BY_COUNT[leaf[0]], "once"
    return "household", "each"


def may_collect_for(member):
    """A minor's share is collected by an adult of the household, who is the
    one authenticated: a small child cannot give a usable fingerprint."""
    return _age(member) < ADULT_AGE


def default_collector(members):
    """The adult who collects for a minor unless the officer picks another:
    the head if an adult, else the oldest adult."""
    adults = [m for m in members if _age(m) >= ADULT_AGE and m.get("individual_progres_id")]
    head = [m for m in adults if m.get("relationship_to_head") == "HEAD"]
    return (head or sorted(adults, key=_age, reverse=True) or [None])[0]
RULE_OPERATORS = [
    (">", "greater than"),
    (">=", "at least"),
    ("<", "less than"),
    ("<=", "at most"),
    ("=", "equal to"),
    ("!=", "not equal to"),
]
_OPS = {
    ">": lambda a, b: a > b, ">=": lambda a, b: a >= b, "<": lambda a, b: a < b,
    "<=": lambda a, b: a <= b, "=": lambda a, b: a == b, "!=": lambda a, b: a != b,
}

# Fallback if Master Data cannot be read: the ASSISTANCE_TYPE codes it is seeded with.
BENEFIT_TYPES = [
    ("CASH_FOR_FOOD", "Cash for Food"),
    ("FOOD_IN_KIND", "Food (in kind)"),
    ("NFI_KIT", "Non-Food Items Kit"),
    ("SHELTER_SUPPORT", "Shelter Support"),
    ("LIVELIHOOD_INPUT", "Livelihood Input"),
    ("EDUCATION_SUPPORT", "Education Support"),
    ("WASH_SUPPORT", "WASH Support"),
    ("ELDERLY_SUPPORT", "Elderly Support (Pension)"),
]
PBMS_BENEFIT_TYPE = {
    "CASH_FOR_FOOD": "CASH_DIGITAL",
    "EDUCATION_SUPPORT": "SERVICE",
    "WASH_SUPPORT": "SERVICE",
    "ELDERLY_SUPPORT": "CASH_DIGITAL",
}


# BENEFIT TYPES (22 Dec 2026): Master Data's ASSISTANCE_TYPE list is the one
# place they live. PBMS › Master Data › Benefit types (benefit_type.py) reads
# and writes it through these three, the same connection the programme and
# partner lists are published with (program.rpcms_publish_to_master_data).
BENEFIT_ATTRIBUTE = "ASSISTANCE_TYPE"


def benefit_code_for(name):
    """'Education Support' -> 'EDUCATION_SUPPORT': the code a type is stored by."""
    return re.sub(r"[^A-Za-z0-9]+", "_", name or "").strip("_").upper()


def md_benefit_types():
    """[{code, name, sequence}] in Master Data's order."""
    return [{"code": r["value_code"], "name": r["value_display"],
             "sequence": r["sort_order"] or 0}
            for r in rows("RPCMS_MASTER_DATA_DSN",
                          "select value_code, value_display, sort_order "
                          "from g2p_attribute_values where attribute_id = %s "
                          "order by sort_order, value_code", (BENEFIT_ATTRIBUTE,))]


def md_save_benefit_type(code, name, sequence):
    """Add or rename one type in Master Data (the code never changes)."""
    with connect("RPCMS_MASTER_DATA_DSN") as conn, conn.cursor() as cur:
        cur.execute("update g2p_attribute_values set value_display = %s, sort_order = %s "
                    "where attribute_id = %s and value_code = %s",
                    (name, sequence, BENEFIT_ATTRIBUTE, code))
        if not cur.rowcount:
            cur.execute("insert into g2p_attribute_values (value_id, attribute_id, value_code, "
                        "value_display, parent_value_id, sort_order) "
                        "values (%s, %s, %s, %s, null, %s)",
                        ("at-" + code.lower().replace("_", "-"), BENEFIT_ATTRIBUTE, code,
                         name, sequence))


def md_delete_benefit_type(code):
    with connect("RPCMS_MASTER_DATA_DSN") as conn, conn.cursor() as cur:
        cur.execute("delete from g2p_attribute_values where attribute_id = %s "
                    "and value_code = %s", (BENEFIT_ATTRIBUTE, code))



@contextlib.contextmanager
def connect(var):
    try:
        conn = psycopg2.connect(os.environ.get(var) or _DEFAULTS[var], connect_timeout=5)
    except psycopg2.Error as exc:
        raise UserError(f"Cannot reach {_NAMES[var]} ({var}): {exc}") from exc
    try:
        yield conn
        conn.commit()
    finally:
        conn.close()


def rows(var, sql, params=()):
    with connect(var) as conn, conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor) as cur:
        cur.execute(sql, params)
        return [dict(r) for r in cur.fetchall()] if cur.description else []


# ---------------------------------------------------------------- registry
def registry_partners():
    """Every partner in the registry, keyed by partner reference."""
    out = {}
    for r in rows("RPCMS_REGISTRY_DSN",
                  "select functional_record_id as ref, organisation_name as name, "
                  "compliance_status, coalesce(validation_status, 'PENDING') as validation_status, "
                  "coalesce(mou_status, 'DRAFT') as mou_status, mou_signed_by, mou_signed_at, "
                  "permit_expiry_date, contact_person, contact_email, "
                  # Where the partner works: shown in the link dialog, because a
                  # partner serves the households of its programmes in its own zone.
                  "operating_region, operating_districts, operating_settlements, "
                  "operating_zones "
                  "from g2p_register_ngo_partners where record_status = 'ACTIVE' "
                  "and functional_record_id is not null order by organisation_name"):
        out[r["ref"]] = r
    return out


def partner_area_code(p) -> str:
    """Where a partner works: the lowest level it recorded (zone, settlement,
    district, then region). Since 8 Dec 2026 every partner is registered down
    to the zone, and it serves the households of its programmes in that zone;
    a partner registered before then may still stop at a higher level."""
    for key in ("operating_zones", "operating_settlements",
                "operating_districts", "operating_region"):
        if p and p.get(key):
            return p[key]
    return ""


# THE MoU IS OUT OF THE FLOW (25 Nov 2026, client decision): RPCMS cannot hold
# a signed MoU, so linking no longer requires one. The check stays; flip this
# to True to bring it back. The registry has the same switch
# (register_domain/services/domain_services.py) and the two must agree.
MOU_REQUIRED = False


def partner_blockers(p):
    """Why a partner may not be put on a programme. Empty list = it may."""
    if not p:
        return ["not found in the RPCMS registry"]
    out = []
    if p["validation_status"] != "VALIDATED":
        out.append(f"not validated by OPM ({p['validation_status'].lower()})")
    if MOU_REQUIRED and p["mou_status"] != "SIGNED":
        out.append(f"MoU not signed ({p['mou_status'].lower()})")
    if p["compliance_status"] != "COMPLIANT":
        out.append(f"compliance {(p['compliance_status'] or 'not checked').lower()}")
    if p["permit_expiry_date"] and p["permit_expiry_date"] < date.today():
        out.append("NGO Bureau permit expired")
    return out


def zone_rivals(ref, partners):
    """The OTHER registry partners working in this partner's zone, as
    "Name (REF)". Empty when it has the zone to itself.

    ONE PARTNER PER ZONE, ACROSS ALL PROGRAMMES (10 Dec 2026, OPM). Only one
    partner may ever work in a zone, whatever the benefit, so there is never a
    question of which partner serves a household. The registry refuses a
    second partner in a taken zone (G2PRegisterDomainServiceNGOPartner), so
    this is non-empty only for partners recorded before the rule; PBMS refuses
    to link either until the registry is corrected. A REJECTED partner holds
    no zone: it may never operate. Same rule as the registry's zone_holders.
    """
    zone = (partners.get(ref) or {}).get("operating_zones")
    if not zone:
        return []
    return [f"{p['name'] or other} ({other})" for other, p in sorted(partners.items())
            if other != ref and p.get("operating_zones") == zone
            and p.get("validation_status") != "REJECTED"]


# A household may be in several programmes (8 Dec 2026). The registry's
# enrolment table is the authority; this is "enrolled in %s, still active".
_ENROLLED = ("exists (select 1 from g2p_rpcms_programme_enrolments e "
             "where e.internal_record_id = h.internal_record_id "
             "and e.status = 'ACTIVE' and e.programme_code = %s)")


def programme_households(code):
    return rows("RPCMS_REGISTRY_DSN",
                # Every column: officers' rules may use any field of the household.
                "select h.*, "
                "coalesce(h.geo_lowest_level_value_id, h.zone) as location_code "
                "from g2p_register_refugee_households h "
                f"where {_ENROLLED} and h.record_status = 'ACTIVE' "
                "order by h.functional_record_id", (code,))


def household_members(internal_record_ids):
    """{household internal id: [member, ...]} - the people a distribution line
    can be for. Name, sex, age and relationship were given to RPCMS at
    registration; none of it comes from ProGres."""
    out = {rid: [] for rid in internal_record_ids}
    if not internal_record_ids:
        return out
    for r in rows("RPCMS_REGISTRY_DSN",
                  "select link_internal_record_id as hh, individual_progres_id, member_name, "
                  "sex, age, relationship_to_head from g2p_register_household_members "
                  "where record_status = 'ACTIVE' and link_internal_record_id = any(%s) "
                  "order by link_internal_record_id, (relationship_to_head = 'HEAD') desc, "
                  "age desc nulls last, individual_progres_id",
                  (list(internal_record_ids),)):
        out.setdefault(r.pop("hh"), []).append(r)
    return out


def count_programme_households_at(code, location_code):
    """Households enrolled in this programme in this very place.

    A partner serves the households of its programmes in its own zone (since
    8 Dec 2026), so this is how many it serves under `code`. Worked out, not
    stored: nothing on a household names the partner serving it.
    """
    if not location_code:
        return 0
    r = rows("RPCMS_REGISTRY_DSN",
             "select count(*) as n from g2p_register_refugee_households h "
             f"where {_ENROLLED} and h.geo_lowest_level_value_id = %s "
             "and h.record_status = 'ACTIVE'", (code, location_code))
    return r[0]["n"] if r else 0


def count_programme_households(code):
    r = rows("RPCMS_REGISTRY_DSN",
             "select count(*) as n from g2p_register_refugee_households h "
             f"where {_ENROLLED} and h.record_status = 'ACTIVE'", (code,))
    return r[0]["n"] if r else 0


# --------------------------------------------------------------- bg-task DB
def list_registrants(beneficiary_list_id):
    """{registrant_id: {"amount": float, "complete": bool}} for a list."""
    out = {}
    for r in rows("RPCMS_BGTASK_DSN",
                  "select registrant_details, entitlement_process_status "
                  "from beneficiary_list_details where beneficiary_list_id = %s",
                  (beneficiary_list_id,)):
        details = r["registrant_details"]
        if isinstance(details, str):
            details = json.loads(details)
        for item in details or []:
            amounts = item.get("entitlement") or {}
            out[str(item["registrant_id"])] = {
                "amount": float(sum(float(v) for v in amounts.values())) if amounts else 0.0,
                "complete": r["entitlement_process_status"] == "complete",
            }
    return out


# ------------------------------------------------------------------- rules
def rule_text(field, operator, value):
    label = dict(RULE_FIELDS).get(field, field)
    return f"{label} {dict(RULE_OPERATORS).get(operator, operator)} {value}"


# Officers write PBMS's own eligibility rules (Odoo domains) since 18 Dec 2026.
# The Household results tab explains them per household with the small
# evaluator below. PBMS decides who is eligible; this only says why, so a field
# it cannot read makes a rule UNKNOWN (None), never a guessed pass or fail.
def _leaf_holds(leaf, row):
    field, op, value = leaf
    if field not in row or row[field] is None:
        return None
    actual = row[field]
    op = op.lower()
    try:
        if op in ("=", "=="):
            return actual == value
        if op in ("!=", "<>"):
            return actual != value
        if op == ">":
            return actual > value
        if op == ">=":
            return actual >= value
        if op == "<":
            return actual < value
        if op == "<=":
            return actual <= value
        if op == "in":
            return actual in (value or [])
        if op == "not in":
            return actual not in (value or [])
        if op in ("like", "ilike", "not like", "not ilike"):
            hit = (str(value).lower() in str(actual).lower() if op.endswith("ilike")
                   else str(value) in str(actual))
            return not hit if op.startswith("not") else hit
    except TypeError:
        return None
    return None


def _and(a, b):
    if a is False or b is False:
        return False
    return None if a is None or b is None else True


def _or(a, b):
    if a is True or b is True:
        return True
    return None if a is None or b is None else False


def domain_holds(domain, row):
    """True / False / None (cannot tell) for an Odoo domain over one row.

    Prefix notation as Odoo writes it: '&' and '|' take the next two terms,
    '!' the next one, and terms side by side are ANDed.
    """
    terms = ast.literal_eval(domain) if isinstance(domain, str) else list(domain or [])
    pos = 0

    def term():
        nonlocal pos
        t = terms[pos]
        pos += 1
        if t == "&":
            return _and(term(), term())
        if t == "|":
            return _or(term(), term())
        if t == "!":
            v = term()
            return None if v is None else not v
        if isinstance(t, (list, tuple)) and len(t) == 3:
            return _leaf_holds(t, row)
        return True  # (1, '=', 1) and the like: always true

    result = True
    while pos < len(terms):
        result = _and(result, term())
    return result


def domain_fields(domain):
    terms = ast.literal_eval(domain) if isinstance(domain, str) else list(domain or [])
    return [t[0] for t in terms if isinstance(t, (list, tuple)) and len(t) == 3]


def explain_rule(rule, row):
    """{'text', 'actual', 'passed'} for one PBMS rule and one household."""
    shown = [f for f in domain_fields(rule["domain"]) if f != "enrolled_in"]
    return {"text": rule.get("description") or rule.get("mnemonic") or rule["domain"],
            # Under the field's own label, as the rule names it.
            "actual": ", ".join(f"{dict(RULE_FIELDS).get(f, f)} is {row.get(f)}"
                                for f in dict.fromkeys(shown)),
            "passed": domain_holds(rule["domain"], row)}


def domain_for(field, operator, value):
    lit = repr(value) if isinstance(value, (int, float)) else repr(str(value))
    return f"[({field!r}, {operator!r}, {lit})]"


# An eligibility rule as an officer states it (18 Dec 2026): one household
# count, a comparison and a number, as main's rule builder had them. Read back
# from PBMS's domain, so rules written before (or by the demo seed) show too.
def parse_condition(domain):
    """(field, operator, value) for a one-condition rule on a household count,
    or None for anything else (rule 1, several conditions, not a domain)."""
    try:
        leaves = ast.literal_eval(domain or "")
    except (ValueError, SyntaxError):
        return None
    if not isinstance(leaves, (list, tuple)) or len(leaves) != 1:
        return None
    leaf = leaves[0]
    if not isinstance(leaf, (list, tuple)) or len(leaf) != 3:
        return None
    field, op, value = leaf
    if field not in dict(RULE_FIELDS) or op not in dict(RULE_OPERATORS) \
            or isinstance(value, bool) or not isinstance(value, (int, float)) \
            or value != int(value):
        return None
    return field, op, int(value)


# The query the registry adapter runs for ONE rule, shown beside it as play's
# PBMS does. Our PBMS has no such view, so it is written here, in the shape
# the adapter's SQLAlchemy produces (models/register_refugee_household.py in
# the registry adapters): enrolled_in is an EXISTS on the enrolment rows.
HOUSEHOLDS = '"g2p_register_refugee_households"'
ENROLMENTS = '"g2p_rpcms_programme_enrolments"'
_SQL_OPS = {"=": "=", "!=": "!=", ">": ">", ">=": ">=", "<": "<", "<=": "<=",
            "in": "IN", "not in": "NOT IN", "like": "LIKE", "ilike": "ILIKE"}


def _sql_literal(value):
    if isinstance(value, bool):
        return "TRUE" if value else "FALSE"
    if isinstance(value, (int, float)):
        return str(value)
    if isinstance(value, (list, tuple)):
        return "(" + ", ".join(_sql_literal(v) for v in value) + ")"
    return "'" + str(value).replace("'", "''") + "'"


def _sql_leaf(field, op, value):
    if field == "enrolled_in":
        codes = value if isinstance(value, (list, tuple)) else [value]
        found = (f"EXISTS (SELECT 1 FROM {ENROLMENTS} WHERE "
                 f"{ENROLMENTS}.internal_record_id = {HOUSEHOLDS}.internal_record_id AND "
                 f"{ENROLMENTS}.status = 'ACTIVE' AND "
                 f"{ENROLMENTS}.programme_code IN {_sql_literal(list(codes))})")
        return ("NOT " + found) if op in ("!=", "not in") else found
    column = f'{HOUSEHOLDS}."{field}"'
    if (value is None or value is False) and op in ("=", "!="):
        return f"{column} IS {'NOT ' if op == '!=' else ''}NULL"
    return f"{column} {_SQL_OPS[op]} {_sql_literal(value)}"


def rule_sql(domain):
    """The SELECT for one rule's domain; None if it is not a plain AND of
    conditions (the officer then sees no query rather than a wrong one)."""
    try:
        leaves = ast.literal_eval(domain or "[]")
        clauses = [_sql_leaf(*leaf) for leaf in leaves if leaf != "&"]
    except (ValueError, SyntaxError, TypeError, KeyError):
        return None
    sql = f"SELECT {HOUSEHOLDS}.internal_record_id FROM {HOUSEHOLDS}"
    if clauses:
        sql += " WHERE " + " AND ".join(f"({c})" for c in clauses)
    return sql
