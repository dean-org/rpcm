'use client';

import { useTranslations } from 'next-intl';

import type { BatchState, HouseholdState } from './types';

/**
 * The staff UI reads its labels from the registry's own `registry_languages`
 * table, so a key that has not been seeded yet simply is not there. Every
 * string on these screens therefore asks for the key and falls back to the
 * English, which is how the rest of this UI does it too.
 */
export function useLabel() {
    const t = useTranslations();
    return (key: string, fallback: string) => (t.has(key) ? t(key) : fallback);
}

/** How far an upload has got. */
export const BATCH_STATE_TONE: Record<BatchState, string> = {
    REJECTED: 'text-toast-failed',
    // Accepted, but its columns are not matched to the form yet - nothing has
    // been validated and nothing is staged.
    UNMAPPED: 'text-amber-500',
    STAGED: 'text-neutral-first/70',
    AUTHENTICATING: 'text-amber-500',
    AUTHENTICATED: 'text-neutral-first',
    SUBMITTING: 'text-amber-500',
    COMPLETED: 'text-toast-success',
    DISCARDED: 'text-neutral-first/40',
};

/**
 * The batch's state in words. The screens used to print the enum itself
 * ("UNMAPPED", "AUTHENTICATED"), which reads like a log line, not a status.
 */
export const BATCH_STATE_LABEL: Record<BatchState, { key: string; label: string }> = {
    REJECTED: { key: 'rpcms_import_batch_rejected', label: 'File refused' },
    UNMAPPED: { key: 'rpcms_import_batch_unmapped', label: 'Columns to match' },
    STAGED: { key: 'rpcms_import_batch_staged', label: 'Checked' },
    AUTHENTICATING: { key: 'rpcms_import_batch_authenticating', label: 'Checking with ProGres' },
    AUTHENTICATED: { key: 'rpcms_import_batch_authenticated', label: 'ProGres checked' },
    SUBMITTING: { key: 'rpcms_import_batch_submitting', label: 'Registering' },
    COMPLETED: { key: 'rpcms_import_batch_completed', label: 'Sent for approval' },
    DISCARDED: { key: 'rpcms_import_batch_discarded', label: 'Discarded' },
};

/** "1 child", "3 children". English only, which is all these screens ship. */
export function plural(n: number, one: string, many: string): string {
    return `${n} ${n === 1 ? one : many}`;
}

/** What ProGres v4 answered, in words. It only ever says yes, no, or nothing. */
export const PROGRES_ANSWER: Record<string, { key: string; label: string; tone: string }> = {
    YES: { key: 'rpcms_import_answer_yes', label: 'Yes', tone: 'text-toast-success' },
    NO: { key: 'rpcms_import_answer_no', label: 'No', tone: 'text-toast-failed' },
    UNAVAILABLE: { key: 'rpcms_import_answer_none', label: 'No answer', tone: 'text-amber-500' },
};

/**
 * One entry's state, said in words rather than in the enum. PROGRES_UNAVAILABLE
 * is deliberately not phrased as a refusal: ProGres not answering is not a
 * verdict on a refugee, and an officer must be able to tell the two apart.
 */
export const HOUSEHOLD_STATE: Record<
    HouseholdState,
    { key: string; label: string; tone: string }
> = {
    INVALID: {
        key: 'rpcms_import_state_invalid',
        label: 'Failed the checks',
        tone: 'text-toast-failed',
    },
    READY: {
        key: 'rpcms_import_state_ready',
        label: 'Awaiting ProGres',
        tone: 'text-neutral-first/70',
    },
    AUTHENTICATED: {
        key: 'rpcms_import_state_authenticated',
        label: 'Authenticated',
        tone: 'text-toast-success',
    },
    NOT_AUTHENTICATED: {
        key: 'rpcms_import_state_not_authenticated',
        label: 'Not authenticated',
        tone: 'text-toast-failed',
    },
    PROGRES_UNAVAILABLE: {
        key: 'rpcms_import_state_progres_unavailable',
        label: 'No answer yet',
        tone: 'text-amber-500',
    },
    SUBMITTED: {
        key: 'rpcms_import_state_submitted',
        label: 'Submitted for approval',
        tone: 'text-toast-success',
    },
    SUBMIT_FAILED: {
        key: 'rpcms_import_state_submit_failed',
        label: 'Not submitted',
        tone: 'text-toast-failed',
    },
};

/** Where a submitted household's approval has got to. */
export const APPROVAL_STATE: Record<string, { key: string; label: string; tone: string }> = {
    PENDING: {
        key: 'rpcms_import_approval_pending',
        label: 'Waiting for approval',
        tone: 'text-amber-500',
    },
    APPROVED: {
        key: 'rpcms_import_approval_approved',
        label: 'Approved · in the register',
        tone: 'text-toast-success',
    },
    REJECTED: {
        key: 'rpcms_import_approval_rejected',
        label: 'Rejected',
        tone: 'text-toast-failed',
    },
};

export function formatWhen(value: string | null): string {
    if (!value) return '-';
    const when = new Date(value);
    if (Number.isNaN(when.getTime())) return value;
    return when.toLocaleString();
}
