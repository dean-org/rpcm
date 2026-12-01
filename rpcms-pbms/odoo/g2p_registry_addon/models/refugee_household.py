from odoo import fields, models


class G2PRegisterRefugeeHousehold(models.Model):
    """RPCMS refugee household, read-only in PBMS (_auto = False).

    Distinct from g2p.register.households: a refugee household is identified by
    a UNHCR ProGres ID and located by settlement and zone. It carries NO
    dwelling, utilities or tenure fields, because RPCMS does not collect them,
    and NO personal data from ProGres v4, because the ProGres integration is
    authentication only — yes/no plus a reference and a time.
    """

    _name = "g2p.register.refugee_households"
    _description = "Register Refugee Household"
    _inherit = "g2p.registry"
    _auto = False

    # Group identifier in the DCI template. For a refugee household this IS the
    # ProGres ID — an identifier, never a key into ProGres data.
    functional_record_id = fields.Char(string="Functional Record ID", index=True)
    # Not part of the DCI spec. Usable with the DB connector only.
    link_internal_record_id = fields.Char(string="Link Internal Record ID", index=True)
    # Not part of the DCI spec. Usable with the DB connector only.
    link_foundational_id = fields.Char(string="Link Foundational ID", index=True)
    # Not part of the DCI spec. Usable with the DB connector only.
    record_name = fields.Char(string="Record Name")
    # Not part of the DCI spec. Usable with the DB connector only.
    created_by = fields.Char(string="Created By")
    created_at = fields.Datetime(string="Created At")
    last_approved_at = fields.Datetime(string="Last Approved At")
    # Not part of the DCI spec. Usable with the DB connector only.
    last_approved_by = fields.Char(string="Last Approved By")
    # Not part of the DCI spec. Usable with the DB connector only.
    search_text = fields.Text(string="Search Text")
    # Not part of the DCI spec. Usable with the DB connector only.
    record_status = fields.Selection(
        selection=[
            ("active", "Active"),
            ("inactive", "Inactive"),
            ("archived", "Archived"),
        ],
        string="Record Status",
        default="active",
    )
    # Not part of the DCI spec. Usable with the DB connector only.
    record_status_reason = fields.Char(string="Record Status Reason")

    # --- geo ---------------------------------------------------------------
    latitude = fields.Char(string="Latitude")
    longitude = fields.Char(string="Longitude")
    # Not part of the DCI spec. Usable with the DB connector only.
    altitude = fields.Char(string="Altitude")
    # Not part of the DCI spec. Usable with the DB connector only.
    plus_code = fields.Char(string="Plus Code", index=True)
    address_line_1 = fields.Char(string="Address Line 1")
    address_line_2 = fields.Char(string="Address Line 2")
    # Not part of the DCI spec. Usable with the DB connector only.
    postal_code = fields.Char(string="Postal Code", index=True)
    # Not part of the DCI spec. Usable with the DB connector only.
    country_code = fields.Char(string="Country Code", index=True)

    # --- refugee identity (opaque identifiers only) -------------------------
    progres_id = fields.Char(string="ProGres ID", index=True)
    id_expiry_date = fields.Date(string="Refugee ID Expiry Date", index=True)

    # --- composition --------------------------------------------------------
    household_size = fields.Integer(string="Household Size")
    number_of_children = fields.Integer(string="Number of Children")
    number_of_female_members = fields.Integer(string="Number of Female Members")
    number_of_male_members = fields.Integer(string="Number of Male Members")

    # --- settlement location ------------------------------------------------
    settlement = fields.Char(string="Settlement", index=True)
    zone = fields.Char(string="Zone", index=True)
    village = fields.Char(string="Village")
    district = fields.Char(string="District", index=True)
