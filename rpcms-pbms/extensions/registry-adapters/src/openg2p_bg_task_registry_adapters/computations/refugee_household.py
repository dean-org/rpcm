"""RPCMS refugee-household computations.

Reuses HouseholdSummaries deliberately: the beneficiary-list summary is about
household composition statistics, which are the same question for a refugee
household as for any other. A summary row is keyed by beneficiary_list_id, and
a beneficiary list belongs to exactly one register, so the two registers can
never collide in that table.
"""

from ..dci import identifier_value
from ..models import G2PRegisterRefugeeHousehold
from ..schema import G2PRegisterRefugeeHouseholdPayload
from ._base import RegistryDB, RegistryDCI
from ._dci_records import as_int
from ._summary import HouseholdSummaries


class RefugeeHouseholdDB(HouseholdSummaries, RegistryDB):
    # The cross-partner duplicate rule that ran here over each batch of
    # eligible households is retired with the registry's assistance ledger
    # (17 Dec 2026): one partner per zone, households registered to the zone
    # and one programme per benefit type at a time already rule out the same
    # aid from two partners. Eligibility is the plain RegistryDB one.
    model = G2PRegisterRefugeeHousehold
    payload = G2PRegisterRefugeeHouseholdPayload


class RefugeeHouseholdDCI(HouseholdSummaries, RegistryDCI):
    payload = G2PRegisterRefugeeHouseholdPayload
    reg_type = "RefugeeHousehold"
    reg_record_type = "RefugeeHousehold"
    match_field = "functional_record_id"
    fields = {
        "functional_record_id",
        "progres_id",
        "latitude",
        "longitude",
        "address_line_1",
        "household_size",
        "number_of_children",
        "number_of_female_members",
        "number_of_male_members",
        "settlement",
        "zone",
        "created_at",
        "last_approved_at",
    }

    @staticmethod
    def flat(record: dict) -> dict:
        family = record.get("family_details") or {}
        place = family.get("place") or {}
        geo = place.get("geo") or {}
        extra = (record.get("additional_attributes") or [{}])[0]
        functional_record_id = identifier_value(
            record, ("family_details", "group_identifier")
        )
        return {
            "functional_record_id": functional_record_id,
            # The ProGres ID IS the functional record id for a refugee
            # household. It is an identifier, never a key into ProGres data.
            "progres_id": functional_record_id,
            "latitude": geo.get("latitude"),
            "longitude": geo.get("longitude"),
            "address_line_1": place.get("name"),
            "household_size": as_int(family.get("group_size")),
            "number_of_children": as_int(extra.get("number_of_children")),
            "number_of_female_members": as_int(extra.get("number_of_female_members")),
            "number_of_male_members": as_int(extra.get("number_of_male_members")),
            "settlement": extra.get("settlement"),
            "zone": extra.get("zone"),
            "created_at": family.get("registration_date"),
            "last_approved_at": family.get("last_updated"),
        }
