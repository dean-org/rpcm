"""Every household and every partner has a FULL address: down to the zone.

WHY (8 Dec 2026)
  Who serves a household now follows from where it is: the partners linked to
  its programme who work in its zone (assignment/service.py). That only works
  if both are recorded at the same, lowest level. A household recorded as
  "Bidibidi" could be in any of five zones, and a partner recorded as "West
  Nile" covers a whole region - the "wide area" problem. Matching one against
  the other means guessing. So both are required down to the 4th level of the
  hierarchy:

      region › district › settlement › zone

  and a household is served by a partner when their zones are the same. Only
  ONE partner may work in a zone, across all programmes (10 Dec 2026, OPM;
  domain_services.require_own_zone), so that partner is never in question.

WHERE IT IS ENFORCED
  * the staff forms - the location widget is `widget-required`, which keeps
    back a value until every level is picked;
  * every section save and change request, and the whole submission before
    approval - the domain services call `require_full_address`, so an API
    client, an old draft or a change request cannot get round the widget;
  * the bulk import - each file line's location must be a zone code, checked
    when the file is read, and shown on the upload screen (bulk_import/service.py).

  Records registered before this rule keep what they had. The assignment
  screen says when a household's address stops short of the zone, and it is
  not assigned until the zone is recorded.
"""

from __future__ import annotations

import json
import logging

_logger = logging.getLogger("refugee-full-address")

LEVELS = ("region", "district", "settlement", "zone")
FULL_LEVEL = LEVELS[-1]
EXAMPLE = "UG-WN-YUM-BDB-Z1"
SHAPE = "region › district › settlement › zone"


def lowest(hierarchy) -> dict:
    """The last level of a geo hierarchy document, or {}."""
    if isinstance(hierarchy, str):
        try:
            hierarchy = json.loads(hierarchy)
        except ValueError:
            return {}
    levels = (hierarchy or {}).get("hierarchy") if isinstance(hierarchy, dict) else None
    if not levels or not isinstance(levels[-1], dict):
        return {}
    return levels[-1]


def is_full(hierarchy) -> bool:
    level = lowest(hierarchy)
    return (level.get("level_mnemonic") or level.get("level") or "").lower() == FULL_LEVEL


def problem(what: str, code: str | None, hierarchy, *, reachable: bool = True) -> str | None:
    """Why this is not a full address, in words; None when it is.

    `what` is who the address belongs to ("The household", "The partner").
    """
    if not code:
        return (f"{what} has no address. Give the full address, down to the "
                f"zone: {SHAPE}.")
    if not hierarchy:
        if not reachable:
            return (f"{what}'s address ({code}) could not be checked: Master Data "
                    f"did not answer. Try again in a moment.")
        return (f"'{code}' is not a location Master Data knows. Give the full "
                f"address, down to the zone: {SHAPE}.")
    if is_full(hierarchy):
        return None
    level = lowest(hierarchy)
    name = level.get("level_value_mnemonic") or level.get("level_value_id") or code
    kind = (level.get("level_mnemonic") or level.get("level") or "upper level").lower()
    return (f"{what}'s address stops at the {kind} ({name}). Give the full "
            f"address, down to the zone: {SHAPE}.")


async def hierarchy_for(code: str, given=None) -> tuple[dict | None, bool]:
    """(the hierarchy of `code`, whether Master Data could be asked).

    The form's widget sends the chain it picked; it is used when it ends at
    `code`. Otherwise the platform's own Master Data lookup answers, which is
    the same one that fills `geo_code_hierarchy_json` on the row.
    """
    if isinstance(given, str):
        try:
            given = json.loads(given)
        except ValueError:
            given = None
    if lowest(given).get("level_value_id") == code:
        return given, True
    try:
        from openg2p_registry_core.services import G2PGeoHierarchyService

        service = G2PGeoHierarchyService.get_component()
        if service is None:
            return None, False
        return await service.get_geo_hierarchy(code), True
    except Exception as exc:  # noqa: BLE001
        _logger.warning("Master Data not asked about %s: %s", code, exc)
        return None, False


async def require_full_address(record: dict, what: str) -> None:
    """Refuse a record whose address stops short of the zone.

    Only when the record carries the address at all: a section that does not
    hold the location widget is none of this check's business.
    """
    if not isinstance(record, dict) or "geo_lowest_level_value_id" not in record:
        return
    code = (record.get("geo_lowest_level_value_id") or "").strip()
    hierarchy, reachable = (await hierarchy_for(code, record.get("geo_code_hierarchy_json"))
                            if code else (None, True))
    message = problem(what, code, hierarchy, reachable=reachable)
    if message:
        from openg2p_registry_core.errors import G2PRegistryErrorCodes, G2PRegistryException

        raise G2PRegistryException(
            code=G2PRegistryErrorCodes.REQUEST_VALIDATION_ERROR.value[1], message=message)
