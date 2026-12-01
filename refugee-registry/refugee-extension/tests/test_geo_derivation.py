"""The derived geo columns are a cache of the Master Data hierarchy (C2).

The hierarchy shape is what the platform's geo-hierarchy widget writes: each
level carries its CODE (level_value_id) and its NAME (level_value_mnemonic).
The columns keep the CODE.
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from openg2p_registry_refugee_extension.register_domain.services.geo_derivation import (  # noqa: E402
    GeoDerivationService,
)

MARY_PONI_HIERARCHY = {
    "hierarchy": [
        {"level_mnemonic": "region", "level_value_id": "UG-WN", "level_value_mnemonic": "West Nile"},
        {"level_mnemonic": "district", "level_value_id": "UG-WN-YUM", "level_value_mnemonic": "Yumbe"},
        {"level_mnemonic": "settlement", "level_value_id": "UG-WN-YUM-BDB", "level_value_mnemonic": "Bidibidi"},
        {"level_mnemonic": "zone", "level_value_id": "UG-WN-YUM-BDB-Z3", "level_value_mnemonic": "Zone 3"},
    ]
}
NONE = {"region": None, "district": None, "settlement": None, "zone": None, "village": None}


def test_flattens_to_codes_not_names():
    assert GeoDerivationService.flatten(MARY_PONI_HIERARCHY) == {
        "region": "UG-WN", "district": "UG-WN-YUM", "settlement": "UG-WN-YUM-BDB",
        "zone": "UG-WN-YUM-BDB-Z3", "village": None,
    }


def test_accepts_the_hierarchy_as_a_json_string():
    """The widget preserves the stored shape, which may be a string."""
    import json

    assert GeoDerivationService.flatten(json.dumps(MARY_PONI_HIERARCHY))["zone"] == "UG-WN-YUM-BDB-Z3"
    assert GeoDerivationService.flatten("not json") == NONE


def test_missing_hierarchy_yields_all_none_rather_than_raising():
    assert GeoDerivationService.flatten(None) == NONE
    assert GeoDerivationService.flatten({}) == NONE


def test_unknown_levels_are_ignored_not_fatal():
    """Master Data may carry levels RPCMS does not report on."""
    out = GeoDerivationService.flatten({
        "hierarchy": [
            {"level_mnemonic": "country", "level_value_id": "UG"},
            {"level_mnemonic": "sub_county", "level_value_id": "UG-ODR"},
            {"level_mnemonic": "zone", "level_value_id": "UG-WN-YUM-BDB-Z4"},
        ]
    })
    assert out["zone"] == "UG-WN-YUM-BDB-Z4"
    assert out["district"] is None


def test_apply_sets_the_columns_on_a_record():
    class Row:
        geo_code_hierarchy_json = MARY_PONI_HIERARCHY
        region = district = settlement = zone = village = None

    row = Row()
    GeoDerivationService().apply(row)
    assert (row.region, row.district, row.settlement, row.zone) == (
        "UG-WN", "UG-WN-YUM", "UG-WN-YUM-BDB", "UG-WN-YUM-BDB-Z3",
    )


def test_assistance_type_is_not_an_enum_in_this_codebase():
    """C2: the vocabulary lives in Master Data, not here."""
    from openg2p_registry_refugee_extension.register_domain.models import enums

    assert not hasattr(enums, "AssistanceTypeEnum")
    assert enums.MASTER_DATA_ATTRIBUTE_ASSISTANCE_TYPE == "ASSISTANCE_TYPE"
    # The demo fixture exists, but only as seed data.
    assert "CASH_FOR_FOOD" in enums.DEMO_ASSISTANCE_TYPES
