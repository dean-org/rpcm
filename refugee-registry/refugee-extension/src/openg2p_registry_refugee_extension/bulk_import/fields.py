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
    "refugee_household_intake_form": "progres_id",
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


def group_by_field(form_id: str, fields: list[ImportField]) -> str | None:
    """The field whose value groups lines into one record."""
    declared = GROUP_BY.get(form_id)
    if declared and any(f.field_id == declared for f in fields):
        return declared
    return declared
