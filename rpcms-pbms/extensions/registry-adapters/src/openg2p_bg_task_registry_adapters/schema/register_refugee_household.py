from typing import Optional

from .registry import G2PRegistryPayload


class G2PRegisterRefugeeHouseholdPayload(G2PRegistryPayload):
    functional_record_id: Optional[str] = None
    progres_id: Optional[str] = None
    id_expiry_date: Optional[str] = None
    household_size: Optional[int] = None
    number_of_children: Optional[int] = None
    number_of_female_members: Optional[int] = None
    number_of_male_members: Optional[int] = None
    number_of_elderly_members: Optional[int] = None
    settlement: Optional[str] = None
    zone: Optional[str] = None
    village: Optional[str] = None
    district: Optional[str] = None
    region: Optional[str] = None
    programme_code: Optional[str] = None
    programmes: Optional[str] = None
    registered_by_partner: Optional[str] = None
    address_line_1: Optional[str] = None
    address_line_2: Optional[str] = None
    country_code: Optional[str] = None
