/** The shapes the extension's assignment API returns. */

export interface AssignmentOverview {
    /** Active households in the register. */
    total: number;
    without_partner: number;
    /** Has a partner, has no programme yet. */
    without_programme: number;
    assigned: number;
}

export interface AssignPartner {
    partner_ref: string;
    name: string;
    location_code: string | null;
    location_name: string | null;
    /** How many households it already has. */
    households: number;
    /**
     * Why it may not be used, in words. A blocked partner is still LISTED:
     * "not in the list" sends an officer hunting, "MoU not signed" sends them
     * to the person who can sign it.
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
    /** Where it may register households. Empty means PBMS is not finished. */
    target_area_codes: string[];
    target_areas: string[];
}

export interface AssignHousehold {
    /** The register's own key, and what an assignment is sent with. */
    internal_record_id: string;
    progres_id: string | null;
    household_size: number | null;
    number_of_children: number | null;
    registered_at: string | null;
    location_code: string | null;
    location_name: string | null;
    partner_ref: string | null;
    programme_code: string | null;
}

export interface HouseholdPage {
    /** Everything the filter matches, not just this page. */
    total: number;
    shown: number;
    households: AssignHousehold[];
    /** Set when the page was asked for one partner's households only. */
    partner_area: { code: string; name: string; partner: string } | null;
    /** How many the other filters matched but lie outside that partner's area. */
    outside_partner_area: number;
}

export interface NotAssigned {
    internal_record_id: string;
    progres_id: string | null;
    reason: string;
}

export interface AssignResult {
    kind: 'PARTNER' | 'PROGRAMME';
    value: string;
    assigned: number;
    skipped: number;
    /** How many of the assigned ones already had a different value. */
    reassigned: number;
    not_assigned: NotAssigned[];
    overview: AssignmentOverview;
}

/** What the screens may filter the pool by. */
export interface HouseholdFilters {
    partner_ref?: string;
    unassigned?: boolean;
    /** 'none', 'any', or a programme code. */
    programme?: string;
    location_code?: string;
    search?: string;
    min_age?: number;
    max_age?: number;
    /** Only households inside this partner's operating area. */
    serving_partner?: string;
    limit?: number;
    offset?: number;
}
