"""Flatten the Master Data geo hierarchy into the derived reporting columns.

The authority is `geo_lowest_level_value_id` (Master Data). The platform fills
`geo_code_hierarchy_json` from it automatically. This service reads that JSON
and copies the levels RPCMS reports on — district, settlement, zone, village —
onto the record, so dashboards and the duplicate advisory text do not each have
to walk the hierarchy.

These columns are a cache. They are never authored by hand, and if they ever
disagree with the hierarchy the hierarchy wins. See C2 in docs/DECISIONS.md.
"""

from __future__ import annotations

from openg2p_fastapi_common.service import BaseService

# Master Data level mnemonics -> the RPCMS column that caches them.
# Uganda's refugee geography: region -> district -> settlement -> zone -> village.
#
# The columns hold CODES (Master Data level_value_id, e.g. 'UG-WN-YUM-BDB'),
# never display names, so a renamed settlement cannot split one place into
# two. Screens resolve the code to its name through Master Data.
LEVEL_TO_COLUMN = {
    "region": "region",
    "district": "district",
    "settlement": "settlement",
    "zone": "zone",
    "village": "village",
}


class GeoDerivationService(BaseService):
    """Copies Master Data geo levels onto the derived columns."""

    @staticmethod
    def flatten(geo_code_hierarchy_json: dict | None) -> dict[str, str | None]:
        """Return {column: value} for the levels RPCMS reports on.

        Accepts the shape G2PGeoHierarchyService produces:
            {"hierarchy": [{"level_mnemonic": ..., "level_value_id": ...}, ...]}
        which is also what the platform's geo-hierarchy widget writes. The JSON
        may arrive as a string (the widget preserves the stored shape).
        Unknown levels are ignored rather than raising: Master Data may carry
        levels RPCMS does not report on, and that is not an error.
        """
        out: dict[str, str | None] = dict.fromkeys(LEVEL_TO_COLUMN.values())
        if isinstance(geo_code_hierarchy_json, str):
            import json

            try:
                geo_code_hierarchy_json = json.loads(geo_code_hierarchy_json)
            except ValueError:
                return out
        if not isinstance(geo_code_hierarchy_json, dict):
            return out
        for level in geo_code_hierarchy_json.get("hierarchy") or []:
            if not isinstance(level, dict):
                continue
            mnemonic = level.get("level_mnemonic") or level.get("level") or ""
            column = LEVEL_TO_COLUMN.get(mnemonic.lower())
            if column:
                out[column] = level.get("level_value_id") or level.get(
                    "level_value_mnemonic"
                )
        return out

    def apply(self, record) -> None:
        """Set the derived columns on a record from its own hierarchy JSON."""
        for column, value in self.flatten(
            getattr(record, "geo_code_hierarchy_json", None)
        ).items():
            if hasattr(record, column):
                setattr(record, column, value)
