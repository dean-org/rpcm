"""The CSV contract: a shape check, a column mapping, then the FORM's own rules.

A partner's spreadsheet is whatever it already is. Nothing here knows a column
name, because there is no fixed column list any more:

  1. SHAPE      is it a CSV at all? decodable, one header row, no duplicate or
                blank headers, at least one data row. No column is required and
                no name is expected, so this stage accepts any file a
                spreadsheet can produce.
  2. MAPPING    each of the FORM's fields (see fields.py) is pointed at one of
                the file's columns. Suggested automatically where a name or a
                label matches, confirmed by the officer, and reusable: the same
                headers next time come back with the same mapping.
  3. RULES      the mapped values are checked against what the form declares -
                required, allowed values, pattern, length - plus the few rules
                the form schema cannot express, which are imported from the
                domain service the form itself uses so they cannot drift.

Stages 1 and 3 run with NO database and NO network. The reference checks that
need the database (is this ID already registered, does this location exist)
live in service.py, and ProGres is a gate after all of it.

ONE FILE LINE PER PERSON, grouped by the household column (fields.GROUP_BY):
a temporary label of the officer's own - HH-1, HH-2, ... - repeated on every
line of that household (10 Dec 2026; a member's ProGres ID still works as the
label). It only groups the lines and is never stored: the household is issued
its own ID, HH-<year>-<number>, when it is registered.
That is how partner lists actually arrive, and the registry needs the members
anyway: a household is not valid without exactly one head of household, and its
size is counted from them.

EVERY PERSON HAS THEIR OWN PROGRES ID (8 Dec 2026). A line with no ID is a
person who cannot be registered: they are LEFT OUT and the import says so on
their line, and the rest of the household goes ahead. A household whose head
has no ID is refused whole, because a household is registered under its head.
"""

from __future__ import annotations

import csv
import io
import re
from dataclasses import dataclass, field

from ..register_domain.services.domain_services import NAME_RE
from .fields import ImportField

ISO_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")

# Fields a CSV never carries, and which the import no longer asks for at all.
# The programme is a coordination decision taken over the REGISTER after the
# households are in, on the Assign households screen (see
# ../assignment/service.py):
#
#   - a partner filling a spreadsheet in a settlement has no way to know a PBMS
#     programme code, and a typo in one is only caught at submission;
#   - and the decision is rarely about a whole file.
#
# The partner is not decided at all any more (8 Dec 2026): the partners serving
# a household follow from its zone, which is why the file's location must be a
# zone. `registered_by_partner` only records who registered a household, and a
# file says nothing about that either.
#
# Excluded from the mappable fields, so a column cannot be matched to one by
# accident. A household is therefore submitted with neither.
ASSIGNED_LATER = ("programme_code", "registered_by_partner")

# What the form schema does NOT declare, kept here rather than invented.
# Both come from the domain service the staff form itself validates with
# (register_domain/services/domain_services.py), so the file and the form
# cannot disagree. If the generator ever puts these in the widgets' own
# `widget-data-validation`, delete the entry and the schema takes over.
EXTRA_RULES = {
    "member_name": {
        "pattern": NAME_RE,
        "message": "{value!r} does not look like a name. Letters only - no digits. "
                   "Spaces, hyphens and apostrophes are allowed, for example "
                   "O'Brien or Abdul-Rahman.",
    },
    "age": {
        "range": (0, 120),
        "message": "An age of {value} is not possible. Give 0 to 120.",
    },
}

# Values stored as codes, so case in the file does not matter.
_UPPERCASED = ("select", "geo")


@dataclass(frozen=True)
class Issue:
    """Something wrong, said in a way an officer can act on.

    `line` is the line number in the uploaded file with the header counted as
    line 1, so it matches what a spreadsheet shows. `line` is None for a
    problem with the file as a whole. `column` is the FILE's column name, not
    the form field, because that is what the officer has to go and fix.
    """

    message: str
    line: int | None = None
    column: str | None = None
    # Which check produced this, when a later step needs to find its own issues
    # again. The programme step re-applies its target-area check every time the
    # programme changes, so it must be able to withdraw the issues it raised
    # last time without touching anything the file's own checks said.
    check: str | None = None

    def as_dict(self) -> dict:
        return {"line": self.line, "column": self.column, "message": self.message,
                "check": self.check}


@dataclass
class RecordDraft:
    """One record gathered from its lines, before anything is stored."""

    key: str
    first_line: int
    values: dict[str, str] = field(default_factory=dict)      # record-level fields
    members: list[dict] = field(default_factory=list)         # {"line": n, field: value}
    issues: list[Issue] = field(default_factory=list)

    @property
    def valid(self) -> bool:
        return not self.issues


# ------------------------------------------------------------------ stage 1
def read_any_csv(content: bytes) -> tuple[list[str], list[tuple[int, dict]], list[Issue]]:
    """Decode and parse ANY csv. Only the SHAPE is judged here.

    Returns (headers, [(line_number, {header: cell})], file-level issues). The
    header is line 1, so the first data row is line 2 - the number a
    spreadsheet shows next to it.
    """
    try:
        text = content.decode("utf-8-sig")
    except UnicodeDecodeError:
        return [], [], [Issue("The file is not UTF-8 text. Save it as CSV (UTF-8) "
                              "and upload it again.")]
    if not text.strip():
        return [], [], [Issue("The file is empty.")]

    reader = csv.DictReader(io.StringIO(text))
    headers = [(h or "").strip() for h in (reader.fieldnames or [])]
    issues = check_shape(headers)
    if issues:
        return headers, [], issues

    rows: list[tuple[int, dict]] = []
    for raw in reader:
        # reader.line_num is the line of the FILE, which is what an officer can
        # find in a spreadsheet. Counting the rows DictReader hands back
        # instead would mis-number everything after a blank line - and it skips
        # those silently.
        if not any((v or "").strip() for v in raw.values() if isinstance(v, str)):
            continue                 # a blank line mid-file is not an error
        rows.append((reader.line_num, {h: raw.get(h) for h in headers}))
    if not rows:
        return headers, [], [Issue("The file has a header but no data rows.")]
    return headers, rows, []


def check_shape(headers: list[str]) -> list[Issue]:
    """Can this file be mapped at all? Nothing about WHICH columns it has."""
    if not headers or headers == [""]:
        return [Issue("The file has no header row. The first line must name the columns.")]
    issues: list[Issue] = []
    if any(h == "" for h in headers):
        issues.append(Issue("One of the columns has no name in the header row. "
                            "Every column needs a name to be mapped."))
    duplicates = sorted({h for h in headers if h and headers.count(h) > 1})
    for name in duplicates:
        issues.append(Issue(f"Column '{name}' appears more than once, so a mapping "
                            f"to it would be ambiguous. Give each column its own "
                            f"name.", column=name))
    return issues


# ------------------------------------------------------------------ stage 2
def _norm(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", (text or "").strip().lower()).strip("_")


# What partners actually call these columns. Their files come from their own
# systems, and "Gender", "Full name", "ProGres No" and "Relation" are far more
# common than the form's own words. Keyed by FIELD ID, so a field the form
# drops simply stops being suggested, and a field with no entry here still
# matches on its name and label. Written normalised (see _norm).
SYNONYMS: dict[str, tuple[str, ...]] = {
    # The household column: which lines are one household. "household_id" is
    # what the sample file and most partner exports call it.
    "household_key": ("household", "household_id", "household_key", "hh", "hh_id",
                      "hh_no", "household_no", "household_number",
                      "household_progres_id", "household_progres", "family",
                      "family_id", "group", "group_id", "case_id", "case_no",
                      # 10 Dec 2026: the column is a temporary label, HH-1 ...
                      "household_label", "household_ref", "hh_ref", "hh_label",
                      "temp_id", "temporary_id", "household_temp_id", "hh_temp_id"),
    # Each person's own ProGres ID.
    "individual_progres_id": ("id", "progres", "progres_id", "progres_no",
                              "progres_number", "progres_ref", "unhcr_id", "unhcr_no",
                              "refugee_id", "refugee_no", "individual_id",
                              "individual_progres_id", "member_id", "member_progres_id",
                              "person_id", "id_no", "id_number"),
    "location_code": ("location", "location_code", "zone", "zone_code", "settlement",
                      "settlement_code", "place", "geo", "geo_code", "address_code"),
    "member_name": ("name", "names", "full_name", "fullname", "member", "member_name",
                    "person", "person_name", "beneficiary", "beneficiary_name",
                    "individual_name"),
    "sex": ("sex", "gender", "m_f"),
    "age": ("age", "years", "age_years", "age_in_years"),
    "relationship_to_head": ("relation", "relationship", "relation_to_head", "rel",
                             "role", "relationship_with_head", "relation_with_head",
                             "household_role"),
}

# Words that carry no meaning when comparing a header with a label.
_FILLER = {"no", "number", "the", "of", "to", "in", "a", "an", "code", "nr"}


def _tokens(text: str) -> set[str]:
    return {t for t in _norm(text).split("_") if t and t not in _FILLER}


def _score(spec: ImportField, header: str) -> int:
    """How sure we are that this column fills this field. 0 = not at all."""
    h = _norm(header)
    if not h:
        return 0
    if h in (_norm(spec.field_id), _norm(spec.label)):
        return 100                                   # its own name or label
    if h in SYNONYMS.get(spec.field_id, ()):
        return 90                                    # what partners call it
    # Shared words: "Settlement location" and "Location of household" share
    # "location". Scored low, so a real match above always wins.
    mine = _tokens(spec.field_id) | _tokens(spec.label)
    for word in SYNONYMS.get(spec.field_id, ()):
        mine |= _tokens(word)
    theirs = _tokens(header)
    if not mine or not theirs:
        return 0
    overlap = len(mine & theirs) / len(theirs)
    return int(60 * overlap) if overlap >= 0.5 else 0


def suggest_mapping(headers: list[str], fields: list[ImportField]) -> dict[str, str | None]:
    """Guess field -> column, so the officer confirms rather than types.

    Every (field, column) pair is scored - the field's own name or label, then
    what partners commonly call it (SYNONYMS), then words the two share - and
    the surest pairs are taken first, each column at most once. A field nothing
    scores for is left unmapped rather than guessed at: an empty dropdown is
    obvious, a wrong one is not.
    """
    pairs = sorted(
        ((_score(spec, header), i, spec.field_id, header)
         for i, spec in enumerate(fields) for header in headers),
        key=lambda x: (-x[0], x[1]))
    out: dict[str, str | None] = {f.field_id: None for f in fields}
    taken: set[str] = set()
    for score, _i, field_id, header in pairs:
        if score < 30:
            break
        if out[field_id] is None and header not in taken:
            out[field_id] = header
            taken.add(header)
    return out


def check_mapping(mapping: dict[str, str | None], headers: list[str],
                  fields: list[ImportField]) -> list[Issue]:
    """Is this mapping usable? Checked before a single cell is read."""
    issues: list[Issue] = []
    known = {f.field_id: f for f in fields}
    used: dict[str, str] = {}

    for field_id, header in (mapping or {}).items():
        if field_id not in known:
            issues.append(Issue(f"'{field_id}' is not a field on this form."))
            continue
        if header is None or header == "":
            continue
        if header not in headers:
            issues.append(Issue(f"{known[field_id].label} is mapped to a column "
                                f"'{header}' that is not in the file.", column=header))
            continue
        if header in used:
            issues.append(Issue(
                f"Column '{header}' is mapped to two fields - "
                f"{known[used[header]].label} and {known[field_id].label}. "
                f"One column can fill one field.", column=header))
        used[header] = field_id

    for spec in fields:
        if spec.required and not (mapping or {}).get(spec.field_id):
            issues.append(Issue(f"{spec.label} is required by the form, so a column "
                                f"has to be mapped to it."))
    return issues


# ------------------------------------------------------------------ stage 3
def _cell(row: dict, mapping: dict, field_id: str) -> str:
    header = (mapping or {}).get(field_id)
    if not header:
        return ""
    return (row.get(header) or "").strip()


def apply_mapping(row: dict, mapping: dict, fields: list[ImportField]) -> dict:
    """The file's row as the FORM's fields: {field_id: value}, trimmed, and
    upper-cased where the value is a code rather than free text."""
    out = {}
    for spec in fields:
        value = _cell(row, mapping, spec.field_id)
        out[spec.field_id] = value.upper() if spec.kind in _UPPERCASED else value
    return out


def check_values(values: dict, line: int, mapping: dict,
                 fields: list[ImportField]) -> list[Issue]:
    """Every mapped cell against what the FORM declares for that field."""
    issues: list[Issue] = []

    def bad(spec, message):
        issues.append(Issue(message, line=line,
                            column=(mapping or {}).get(spec.field_id) or spec.field_id))

    for spec in fields:
        value = values.get(spec.field_id, "")
        if not value:
            if spec.required and not spec.skippable:
                bad(spec, f"{spec.label} is empty, and the form requires it."
                          + (f" {spec.helptext}" if spec.helptext else ""))
            continue

        if spec.options and value not in spec.options:
            bad(spec, f"'{value}' is not one of the values {spec.label} accepts: "
                      f"{', '.join(spec.options)}.")
            continue

        if spec.pattern and not re.match(spec.pattern, value):
            bad(spec, spec.pattern_message
                or f"'{value}' is not the right shape for {spec.label}.")
            continue

        if spec.min_length and len(value) < spec.min_length:
            bad(spec, f"{spec.label} is shorter than {spec.min_length} characters.")
            continue
        if spec.max_length and len(value) > spec.max_length:
            bad(spec, f"{spec.label} is longer than {spec.max_length} characters.")
            continue

        if spec.kind == "date" and not ISO_DATE_RE.match(value):
            bad(spec, f"'{value}' is not a date. Write it as YYYY-MM-DD.")
            continue

        rule = EXTRA_RULES.get(spec.field_id) or {}
        if spec.kind == "number" or "range" in rule:
            try:
                number = int(value)
            except ValueError:
                bad(spec, f"'{value}' is not a whole number.")
                continue
            low, high = rule.get("range", (None, None))
            if low is not None and not low <= number <= high:
                bad(spec, rule["message"].format(value=number))
                continue
        if rule.get("pattern") and not rule["pattern"].match(value):
            bad(spec, rule["message"].format(value=value))
    return issues


def group_key(value: str) -> str:
    """The household column as a grouping key: trimmed, inner spaces
    collapsed, upper-cased - so 'hh-1' and 'HH-1 ' are the same household. It
    is a label typed by hand, and a difference of case is not a different
    family."""
    return " ".join((value or "").split()).upper()


def group_records(rows: list[tuple[int, dict]], mapping: dict,
                  fields: list[ImportField], group_by: str) -> tuple[list[RecordDraft], list[Issue]]:
    """Gather lines into records and apply the checks a single line cannot.

    Records come back in the order they first appear, so the ProGres pass later
    runs in file order and an officer can follow it down the spreadsheet.
    """
    record_fields = [f for f in fields if not f.is_member]
    member_fields = [f for f in fields if f.is_member]
    drafts: dict[str, RecordDraft] = {}
    orphans: list[Issue] = []

    for line, row in rows:
        values = apply_mapping(row, mapping, fields)
        issues = check_values(values, line, mapping, fields)
        key = group_key(values.get(group_by, ""))
        if not key:
            # No key, so this line belongs to no record. Reported, not grouped.
            orphans.extend(issues)
            continue
        draft = drafts.get(key)
        if draft is None:
            draft = drafts[key] = RecordDraft(
                key=key, first_line=line,
                values={f.field_id: values[f.field_id] for f in record_fields})
        draft.issues.extend(issues)
        draft.members.append({"line": line,
                              **{f.field_id: values[f.field_id] for f in member_fields}})

        # A record's own columns must agree on every one of its lines.
        for spec in record_fields:
            if spec.field_id == group_by:
                continue
            first, here = draft.values[spec.field_id], values[spec.field_id]
            if first != here:
                draft.issues.append(Issue(
                    f"{key} says {spec.label} is '{first}' on line "
                    f"{draft.first_line} but '{here}' here. One household has one "
                    f"{spec.label.lower()}.", line=line,
                    column=(mapping or {}).get(spec.field_id)))

    _check_members(drafts.values(), member_fields, mapping)
    _check_people_across(drafts.values(), mapping)
    return list(drafts.values()), orphans


# The member field holding each person's own ProGres ID. A form without one
# (any form but the household's) simply skips the rules about it.
INDIVIDUAL_ID = "individual_progres_id"
NO_ID_NOTE = "No ProGres ID, so not registered. Add their ID to include them."


def skipped(member: dict) -> str | None:
    """Why this person is left out of the household, or None if they are in."""
    if INDIVIDUAL_ID in member and not member.get(INDIVIDUAL_ID):
        return NO_ID_NOTE
    return None


def _check_people_across(drafts, mapping) -> None:
    """One person is in one household: the same ProGres ID on two households'
    lines is a mistake in the file, and neither can be registered with it."""
    where: dict[str, list[tuple[str, int]]] = {}
    for draft in drafts:
        for member in draft.members:
            person = member.get(INDIVIDUAL_ID)
            if person:
                where.setdefault(person, []).append((draft.key, member["line"]))
    by_key = {d.key: d for d in drafts}
    for person, places in where.items():
        households = {k for k, _ in places}
        if len(households) < 2:
            continue
        lines = ", ".join(f"line {line} ({key})" for key, line in places)
        for key in households:
            by_key[key].issues.append(Issue(
                f"{person} appears in more than one household: {lines}. A person "
                f"belongs to one household; correct the household column or the ID.",
                line=next(line for k, line in places if k == key),
                column=(mapping or {}).get(INDIVIDUAL_ID)))


def _check_members(drafts, member_fields, mapping) -> None:
    """Rules about the SET of a record's members, which no single line shows."""
    relationship = next((f for f in member_fields
                         if f.field_id == "relationship_to_head"), None)
    name = next((f for f in member_fields if f.field_id == "member_name"), None)
    age = next((f for f in member_fields if f.field_id == "age"), None)
    sex = next((f for f in member_fields if f.field_id == "sex"), None)

    individual = next((f for f in member_fields if f.field_id == INDIVIDUAL_ID), None)
    id_column = (mapping or {}).get(INDIVIDUAL_ID)

    for draft in drafts:
        heads = []
        if relationship is not None:
            heads = [m for m in draft.members if m.get("relationship_to_head") == "HEAD"]
            if len(heads) != 1:
                where = ", ".join(str(m["line"]) for m in heads)
                draft.issues.append(Issue(
                    f"{draft.key} must have exactly one head of household. "
                    + (f"{len(heads)} lines are marked HEAD ({where})." if heads
                       else "None of its lines is marked HEAD."),
                    line=draft.first_line,
                    column=(mapping or {}).get("relationship_to_head")))

        if individual is not None:
            # A household is registered under its head: without the head's own
            # ID there is nothing to register it under.
            if len(heads) == 1 and not heads[0].get(INDIVIDUAL_ID):
                head = heads[0]
                draft.issues.append(Issue(
                    f"The head of household {draft.key}"
                    + (f", {head['member_name']}," if head.get("member_name") else "")
                    + " has no ProGres ID, so the household cannot be registered. "
                      "Add the head's ID.", line=head["line"], column=id_column))
            # The household column is only a label (10 Dec 2026): it need not
            # be anyone's ProGres ID. Until then it had to name one of the
            # household's own people, so a file written that way still works.
            seen_ids: dict[str, int] = {}
            for member in draft.members:
                person = member.get(INDIVIDUAL_ID)
                if not person:
                    continue
                if person in seen_ids:
                    draft.issues.append(Issue(
                        f"{person} is on line {seen_ids[person]} and line "
                        f"{member['line']} of {draft.key}. Each person has their own "
                        f"ProGres ID.", line=member["line"], column=id_column))
                else:
                    seen_ids[person] = member["line"]

        if not (name and age and sex):
            continue
        seen: dict[tuple, int] = {}
        for member in draft.members:
            key = (" ".join((member.get("member_name") or "").lower().split()),
                   member.get("age"), member.get("sex"))
            if not key[0]:
                continue
            if key in seen:
                draft.issues.append(Issue(
                    f"{member['member_name']} is listed twice in {draft.key}: line "
                    f"{seen[key]} and line {member['line']} give the same name, age "
                    f"and sex. Remove one, or correct the details if these are two "
                    f"different people.", line=member["line"],
                    column=(mapping or {}).get("member_name")))
            else:
                seen[key] = member["line"]


# ------------------------------------------------------------------ template
def template_csv(fields: list[ImportField]) -> str:
    """A starter file, built from the form so it cannot go out of date.

    Only a convenience now: any CSV can be mapped, so a partner's own file is
    just as acceptable. The headers are the field names, which means the
    suggested mapping for this file is exact.
    """
    out = io.StringIO()
    writer = csv.writer(out, lineterminator="\n")
    writer.writerow([f.field_id for f in fields])
    for example in _examples(fields):
        writer.writerow(example)
    return out.getvalue()


def _examples(fields: list[ImportField]) -> list[list[str]]:
    """Two households, the first with three members, so the grouping is obvious.

    The household column is a temporary label, HH-1 and HH-2: it only groups
    the lines, and the household gets its real ID when registered. Fictional
    IDs from the mock's spares (mocks/data/progres_individuals.json).
    """
    people = [("Deng Akot", "UGA-00600001", "MALE", "41", "HEAD"),
              ("Ayak Deng", "UGA-00600003", "FEMALE", "38", "SPOUSE"),
              ("Nyibol Deng", "UGA-00600004", "FEMALE", "9", "CHILD"),
              ("Okello Lado", "UGA-00600002", "MALE", "33", "HEAD")]
    keys = ["HH-1"] * 3 + ["HH-2"]
    zones = ["UG-SW-KYE-KYK-Z1"] * 3 + ["UG-SW-KYE-KYK-Z2"]
    rows = []
    for i, (name, person, sex, age, relationship) in enumerate(people):
        member = {"member_name": name, INDIVIDUAL_ID: person, "sex": sex, "age": age,
                  "relationship_to_head": relationship}
        row = []
        for spec in fields:
            if spec.field_id in member:
                row.append(member[spec.field_id])
            elif spec.field_id == "household_key":
                row.append(keys[i])
            elif spec.kind == "geo":
                row.append(zones[i])
            elif spec.kind == "date":
                row.append("2027-03-31" if spec.required else "")
            elif spec.options:
                row.append(spec.options[0])
            else:
                row.append("")
        rows.append(row)
    return rows
