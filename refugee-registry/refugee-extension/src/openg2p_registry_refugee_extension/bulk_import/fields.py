"""What a CSV column can be mapped ONTO: the intake form's own fields.

The import no longer carries a column list. It reads the FORM's configuration -
`g2p_register_sections.section_ui_schema`, the same JSON the staff form renders
- and every field on that form becomes a target a CSV column can be mapped to.
Add a field to the form and it is mappable; mark one readonly and it
disappears; point the import at another form and the whole target list changes
with it. That is what makes the import generic: the file is whatever a partner
already has, and the SCHEMA it is validated against is the form.

WHAT IS LEFT OUT, AND WHY

  readonly widgets   the server owns them - a ProGres outcome, a derived
                     location code. A CSV column for one would let a partner
                     assert its own authentication, which is exactly what the
                     intake hook exists to prevent.
  ASSIGNED_LATER     the programme and the registering partner. Not part of
                     registering a household at all any more: they are assigned
                     over the register afterwards, on their own screens. See
                     contract.py and ../assignment/service.py.
  VIEW_ONLY sections never on the form, so they never reach this module.

THE ONE THING THE FORM DOES NOT SAY is which field groups rows into records: a
form has no notion of "this column is the key". That is domain knowledge, and
it is declared in GROUP_BY below, per form, in the open.

WHAT A FILE HAS THAT THE FORM DOES NOT (8 Dec 2026)
  On the form a household is one screen, so it needs no key. In a file it is a
  set of lines, and something must say which lines belong together. That is
  the HOUSEHOLD column (IMPORT_ONLY below): a temporary label the officer
  makes up - HH-1, HH-2, ... - written the same on every one of its lines
  (since 10 Dec 2026; until then it had to be the ProGres ID of one of its
  members, which still works). It only groups the lines - the household is
  issued its own ID, HH-<year>-<number>, when it is registered - and it is
  never stored on the household.

  Each person's own ProGres ID is a member column on the form. In a file it may
  be left empty (SKIPPABLE below): that person is left out of the household and
  the import says so, rather than the whole household being refused for it. A
  household whose HEAD has no ID is refused (contract._check_members).
"""

from __future__ import annotations

import json
from dataclasses import dataclass

# The geo-hierarchy widget stands for ONE csv column: the lowest-level Master
# Data code. The form calls the widget `location`; the household record stores
# it as geo_lowest_level_value_id and the submission path reads `location_code`
# (service.py _submit_one), so that is the name used here too.
GEO_FIELD = "location_code"

# Which field groups a file's rows into records, per form. A spreadsheet of
# people becomes households by repeating the household's identifier on every
# one of its lines; nothing in the form schema can say which column that is.
GROUP_BY = {
    "refugee_household_intake_form": "household_key",
}

# The household column is a LABEL the officer makes up for the file - HH-1,
# HH-2, ... - not an identifier anyone else holds (10 Dec 2026). Letters,
# digits and - _ . / and single spaces, starting with a letter or digit: enough
# for HH-1, FAMILY 12 or a ProGres ID, which still works. Compared without
# regard to case (contract.group_key), so hh-1 and HH-1 are one household.
HOUSEHOLD_LABEL_MAX = 40
_HOUSEHOLD_LABEL_PATTERN = r"^[A-Za-z0-9](?:[A-Za-z0-9_./-]| (?! ))*$"
_HOUSEHOLD_LABEL_MESSAGE = (
    "The household column is a short label of your own, the same on every line "
    "of one household - for example HH-1, HH-2. Letters, digits and - _ . / only.")

# Member fields whose cell may be EMPTY in a file even though the form requires
# them: the person is left out, not the household. The column must still be
# matched, so a file cannot silently drop everyone's ID.
SKIPPABLE = {
    "refugee_household_intake_form": ("individual_progres_id",),
}


@dataclass(frozen=True)
class ImportField:
    """One mappable target, as the form declares it."""

    field_id: str
    label: str
    section: str                       # section mnemonic
    is_member: bool                    # belongs to the child (list) section
    required: bool = False
    kind: str = "text"                 # text | date | number | select | geo
    options: tuple[str, ...] = ()
    pattern: str | None = None
    pattern_message: str | None = None
    min_length: int | None = None
    max_length: int | None = None
    helptext: str | None = None
    # Required to be MAPPED, but an empty cell leaves that person out rather
    # than failing the line. See SKIPPABLE.
    skippable: bool = False

    def as_dict(self) -> dict:
        return {
            "field_id": self.field_id,
            "label": self.label,
            "section": self.section,
            "is_member": self.is_member,
            "required": self.required,
            "kind": self.kind,
            "options": list(self.options),
            "pattern": self.pattern,
            "pattern_message": self.pattern_message,
            "help": self.helptext,
            "skippable": self.skippable,
        }


# Fields that exist only in a FILE, never on the form. See the module note.
IMPORT_ONLY = {
    "refugee_household_intake_form": (
        ImportField(
            field_id="household_key",
            label="Household",
            section="import",
            is_member=False,
            required=True,
            kind="text",
            pattern=_HOUSEHOLD_LABEL_PATTERN,
            pattern_message=_HOUSEHOLD_LABEL_MESSAGE,
            min_length=1,
            max_length=HOUSEHOLD_LABEL_MAX,
            helptext="A temporary label of your own, the same on every line of "
                     "that household: HH-1, HH-2, ... It only tells the import "
                     "which lines are one household and is never stored. RPCMS "
                     "issues the household its own ID (HH-<year>-<number>) when "
                     "it is registered.",
        ),
    ),
}


def _widgets(node):
    """Every widget in a section schema, at any depth."""
    if isinstance(node, dict):
        if "widget" in node:
            yield node
        for value in node.values():
            yield from _widgets(value)
    elif isinstance(node, list):
        for item in node:
            yield from _widgets(item)


def _options(widget) -> tuple[str, ...]:
    source = widget.get("widget-data-source") or {}
    return tuple(str(o.get("value")) for o in (source.get("options") or [])
                 if o.get("value") is not None)


def _spec(widget, field_id, label, section, is_member) -> ImportField:
    validation = widget.get("widget-data-validation") or {}
    return ImportField(
        field_id=field_id,
        label=label or field_id,
        section=section,
        is_member=is_member,
        required=bool(widget.get("widget-required")),
        kind=widget.get("widget") or "text",
        options=_options(widget),
        pattern=validation.get("pattern"),
        pattern_message=validation.get("patternMessage"),
        min_length=validation.get("minLength"),
        max_length=validation.get("maxLength"),
        helptext=widget.get("widget-data-helptext"),
    )


def fields_from_sections(sections: list[dict], excluded: tuple[str, ...] = ()) -> list[ImportField]:
    """Build the mappable field list from a form's sections.

    `sections` is one dict per section, in form order, carrying
    `section_mnemonic`, `section_ui_schema` (JSON text or dict) and `is_list`
    (true for the child/table section). Order is kept, so the mapping screen
    lists fields the way the form does.
    """
    out: list[ImportField] = []
    seen: set[str] = set()
    for section in sections:
        schema = section.get("section_ui_schema")
        if isinstance(schema, str):
            try:
                schema = json.loads(schema)
            except ValueError:
                continue
        if not isinstance(schema, dict):
            continue
        mnemonic = section.get("section_mnemonic") or ""
        is_list = bool(section.get("is_list"))

        for widget in _widgets(schema):
            kind = widget.get("widget")

            # A table is the child register's rows: its COLUMNS are the fields.
            if kind == "table":
                for column in widget.get("widget-data-columns") or []:
                    key = column.get("column-key")
                    if not key or key in seen or key in excluded:
                        continue
                    if column.get("widget-readonly"):
                        continue
                    seen.add(key)
                    out.append(_spec(column, key,
                                     column.get("widget-label") or column.get("column-label"),
                                     mnemonic, True))
                continue

            if widget.get("widget-readonly"):
                continue        # server-owned: never mappable

            if kind == "geo-hierarchy":
                if GEO_FIELD in seen or GEO_FIELD in excluded:
                    continue
                seen.add(GEO_FIELD)
                spec = _spec(widget, GEO_FIELD, widget.get("widget-label"), mnemonic, is_list)
                out.append(ImportField(**{**spec.__dict__, "kind": "geo"}))
                continue

            field_id = widget.get("widget-id")
            if not field_id or field_id in seen or field_id in excluded:
                continue
            seen.add(field_id)
            out.append(_spec(widget, field_id, widget.get("widget-label"), mnemonic, is_list))
    return out


def for_import(form_id: str, fields: list[ImportField]) -> list[ImportField]:
    """The form's fields as a FILE carries them: the import-only household
    column first, and the skippable member cells marked so."""
    skippable = set(SKIPPABLE.get(form_id, ()))
    adjusted = [ImportField(**{**f.__dict__, "skippable": True})
                if f.field_id in skippable else f for f in fields]
    own = {f.field_id for f in adjusted}
    extra = [f for f in IMPORT_ONLY.get(form_id, ()) if f.field_id not in own]
    return [*extra, *adjusted]


def group_by_field(form_id: str, fields: list[ImportField]) -> str | None:
    """The field whose value groups lines into one record."""
    declared = GROUP_BY.get(form_id)
    if declared and any(f.field_id == declared for f in fields):
        return declared
    return declared
