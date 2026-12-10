/** The shapes the extension's assignment API returns. */

export interface AssignmentOverview {
    /** Active households in the register. */
    total: number;
    /** In no programme at all. */
    without_programme: number;
    /** In at least one programme. */
    assigned: number;
    /** Active enrolments: a household in two programmes counts twice. */
    enrolments: number;
    /** Recorded before addresses had to reach the zone; not assignable yet. */
    address_incomplete: number;
}

export interface AssignPartner {
    partner_ref: string;
    name: string;
    location_code: string | null;
    location_name: string | null;
    /** Recorded down to the zone. A partner that is not serves nobody. */
    full_address: boolean;
    /**
     * Why it may not operate, in words. A blocked partner is still LISTED:
     * "not in the list" sends an officer hunting, "not validated" sends them
     * to the person who can validate it.
     */
    blockers: string[];
}

export interface AssignLocation {
    code: string;
    name: string;
    level: string;
    complete_name: string;
    parent_code: string | null;
}

export interface AssignProgramme {
    code: string;
    name: string;
    starts: string | null;
    ends: string | null;
    /** CASH_FOR_FOOD, ELDERLY_SUPPORT... A household never gets one twice at once. */
    benefit_type: string | null;
    benefit_label: string;
    /** Where it may register households. Empty means PBMS is not finished. */
    target_area_codes: string[];
    target_areas: string[];
    /** The partners PBMS has linked to it. */
    partners: string[];
}

/** A partner serving a household: linked to its programme, in its zone. */
export interface ServingPartner {
    partner_ref: string;
    name: string;
    /** Why it may not operate right now, if anything. */
    blockers: string[];
}

export interface AssignHousehold {
    /** The register's own key, and what an assignment is sent with. */
    internal_record_id: string;
    /** HH-<year>-<number>, or the head's ProGres ID for an older household. */
    household_ref: string | null;
    /** The head's ProGres ID. */
    progres_id: string | null;
    household_size: number | null;
    number_of_children: number | null;
    /** Members aged 60 or over. */
    number_of_elderly_members: number | null;
    registered_at: string | null;
    location_code: string | null;
    location_name: string | null;
    /** Recorded down to the zone. Only then can it be assigned. */
    address_complete: boolean;
    /** Where an incomplete address stops: "the settlement (Bidibidi)". */
    address_stops_at: string | null;
    /** Who registered it. Records history; decides nothing. */
    registered_by: string | null;
    /** Every programme it is enrolled in now (it may be in several). */
    programmes: string[];
    /** Why enrolling it in the programme being worked on would give the same
     *  benefit twice, or null. Shown before anything is pressed. */
    clash: string | null;
    /** The programme the serving partners were worked out for: the one being
     *  enrolled in or listed. Null when neither. */
    served_under: string | null;
    /** Empty: no partner serves this location yet. One partner per zone
     *  (10 Dec 2026); more than one is a clash left from before the rule. */
    serving_partners: ServingPartner[];
}

export interface HouseholdPage {
    /** Everything the filter matches, not just this page. */
    total: number;
    shown: number;
    households: AssignHousehold[];
    /** Set when the page was asked for one programme's target area. */
    programme: AssignProgramme | null;
    /** How many the other filters matched but lie outside that area. */
    outside_target_area: number;
    /** How many the other filters matched but are already in that programme. */
    already_enrolled: number;
    /** Set when who serves whom could not be worked out (PBMS down). */
    serving_error: string | null;
}

export interface NotAssigned {
    internal_record_id: string;
    progres_id: string | null;
    reason: string;
}

export interface AssignResult {
    kind: 'PROGRAMME';
    action: 'ENROL';
    value: string;
    assigned: number;
    skipped: number;
    /** How many of the enrolled ones are also in another programme. */
    in_other_programmes: number;
    /** How many of the assigned ones no partner serves yet. */
    without_partner: number;
    not_assigned: NotAssigned[];
    overview: AssignmentOverview;
}

export interface WithdrawResult {
    kind: 'PROGRAMME';
    action: 'WITHDRAW';
    value: string;
    withdrawn: number;
    skipped: number;
    not_withdrawn: NotAssigned[];
    overview: AssignmentOverview;
}

/** What the screen may filter the pool by. */
export interface HouseholdFilters {
    /** 'none' (in no programme), 'any', or a programme code (enrolled in it). */
    programme?: string;
    location_code?: string;
    search?: string;
    min_age?: number;
    max_age?: number;
    /** The programme about to be enrolled in: inside its target area, not yet in it. */
    for_programme?: string;
    limit?: number;
    offset?: number;
}
