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
    progres_id: string | null;
    location_code: string | null;
    /** "Kyaka II › Zone 1"; null when the code is not a known place. */
    location_name: string | null;
    members: number;
    state: HouseholdState;
    /** Everything ProGres v4 is permitted to return, and nothing else. */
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
    progres_id: string | null;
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
    /** Fields never taken from the file: the programme and the partner, which
     *  are assigned over the register afterwards on /rpcms-assign. */
    assigned_later: string[];
}
