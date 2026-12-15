/** The shapes the extension's staged-import API returns. */

export interface BatchSummary {
    batch_id: string;
    file_name: string;
    uploaded_by: string | null;
    uploaded_at: string | null;
    state: BatchState;
    /** The file's own column names, as uploaded. */
    headers: string[];
    /** field_id -> the file's column that fills it (null = not filled). */
    column_mapping: Record<string, string | null>;
    /** False until a mapping has been applied and the rows validated. */
    columns_matched: boolean;
    /** Set only when the file itself was refused. */
    file_errors: ImportIssue[];
    lines_total: number;
    households_total: number;
    households_invalid: number;
    awaiting_progres: number;
    auth_yes: number;
    auth_no: number;
    auth_unavailable: number;
    submitted: number;
    submit_failed: number;
    /** Submitted, still waiting for an approval decision. Not in the register. */
    awaiting_approval: number;
    /** Approved: in the register, and visible to the assignment screens. */
    approved: number;
    rejected: number;
    progres_is_mock: boolean;
    next_step: string;
}

export type BatchState =
    | 'REJECTED'
    | 'UNMAPPED'
    | 'STAGED'
    | 'AUTHENTICATING'
    | 'AUTHENTICATED'
    | 'SUBMITTING'
    | 'COMPLETED'
    | 'DISCARDED';

export type HouseholdState =
    | 'INVALID'
    | 'READY'
    | 'AUTHENTICATED'
    | 'NOT_AUTHENTICATED'
    | 'PROGRES_UNAVAILABLE'
    | 'SUBMITTED'
    | 'SUBMIT_FAILED';

export interface ImportIssue {
    /** Line in the uploaded file, header counted as line 1. */
    line: number | null;
    column: string | null;
    message: string;
    /**
     * Which check raised it, where a step needs to find its own issues again
     * and withdraw them. Nothing on these screens branches on it.
     */
    check?: string | null;
}

export interface ImportHousehold {
    line: number;
    /**
     * The household column as the file wrote it: a temporary label such as
     * HH-1 (since 10 Dec 2026; one member's ProGres ID also works), used only
     * to group the lines. Not the household's own ID - RPCMS issues that
     * (household_reference) when it is registered.
     */
    progres_id: string | null;
    /** The head's own ProGres ID: the household's, once registered. */
    head_progres_id: string | null;
    /** People who will be registered: an ID, and not refused by ProGres. */
    members_included: number | null;
    location_code: string | null;
    /** "Kyaka II › Zone 1"; null when the code is not a known place. */
    location_name: string | null;
    /** Every line of the household, included or not. */
    members: number;
    state: HouseholdState;
    /** The HEAD's answer. Everything ProGres v4 is permitted to return, and
     *  nothing else; each person's own is on their line. */
    progres_outcome: string | null;
    progres_reference: string | null;
    progres_at: string | null;
    progres_attempts: number;
    submission_id: string | null;
    household_reference: string | null;
    /** PENDING | APPROVED | REJECTED, from the platform's own submission row. */
    approval_status: string | null;
    errors: ImportIssue[];
    submit_error: string | null;
}

export interface ImportLine {
    line: number;
    /** The household column (see ImportHousehold.progres_id). */
    progres_id: string | null;
    /** This person's own ProGres ID. Empty: they are left out. */
    individual_progres_id: string | null;
    /** False: left out of the household, and `note` says why. */
    included: boolean;
    note: string | null;
    progres_outcome: string | null;
    progres_reference: string | null;
    member_name: string | null;
    sex: string | null;
    age: string | null;
    relationship_to_head: string | null;
    valid: boolean;
    errors: ImportIssue[];
}


/** One field of the intake form, as the form itself declares it. */
export interface ImportFieldSpec {
    field_id: string;
    label: string;
    section: string;
    /** True for a field of each household MEMBER rather than the household. */
    is_member: boolean;
    required: boolean;
    kind: string;                    // text | date | number | select | geo
    options: string[];
    pattern: string | null;
    pattern_message: string | null;
    help: string | null;
    /** Must be matched to a column, but an empty cell leaves that person out
     *  rather than failing the line (each member's ProGres ID). */
    skippable?: boolean;
}

/** Everything the column-matching panel needs. */
export interface ColumnsView {
    batch_id: string;
    headers: string[];
    /** The first few rows, so a column's values can be seen while choosing. */
    sample: Record<string, string>[];
    fields: ImportFieldSpec[];
    mapping: Record<string, string | null>;
    issues: ImportIssue[];
    /** Fields never taken from the file: the programme, assigned over the
     *  register afterwards on /rpcms-assign, and "registered by". The
     *  partners serving a household follow from its zone. */
    assigned_later: string[];
}
