'use client';

import { withCsrfHeaders } from '@/shared/utils/csrf';

import type {
    AssignHousehold,
    AssignLocation,
    AssignmentOverview,
    AssignPartner,
    AssignProgramme,
    AssignResult,
    HouseholdFilters,
    HouseholdPage,
} from './types';

const ROOT = '/api/rpcms-assign';

/** An error the screen can show as it came: the API writes these for people. */
export class AssignApiError extends Error {
    readonly status: number;

    constructor(message: string, status: number) {
        super(message);
        this.name = 'AssignApiError';
        this.status = status;
    }
}

async function call<T>(path: string, init?: RequestInit): Promise<T> {
    let res: Response;
    try {
        res = await fetch(`${ROOT}${path}`, {
            credentials: 'include',
            ...init,
            headers: {
                'Content-Type': 'application/json',
                ...withCsrfHeaders(init?.method ?? 'GET'),
                ...(init?.headers ?? {}),
            },
        });
    } catch {
        throw new AssignApiError('The registry could not be reached.', 0);
    }
    const payload = await res.json().catch(() => null);
    if (!res.ok) {
        throw new AssignApiError(
            (payload as { error?: string } | null)?.error ??
                `The registry replied ${res.status}.`,
            res.status,
        );
    }
    return payload as T;
}

function query(filters: HouseholdFilters): string {
    const params = new URLSearchParams();
    for (const [key, value] of Object.entries(filters)) {
        if (value === undefined || value === null || value === '') continue;
        params.set(key, String(value));
    }
    const text = params.toString();
    return text ? `?${text}` : '';
}

export const assignApi = {
    overview: () => call<AssignmentOverview>('/overview'),

    partners: () => call<AssignPartner[]>('/partners'),

    locations: () => call<AssignLocation[]>('/locations'),

    /** The programmes PBMS has linked this partner to, with their target areas. */
    programmes: (partnerRef: string) =>
        call<AssignProgramme[]>(
            `/partners/${encodeURIComponent(partnerRef)}/programmes`,
        ),

    households: (filters: HouseholdFilters) =>
        call<HouseholdPage>(`/households${query(filters)}`),

    /**
     * Partly refused is a normal outcome, not an error: the reply says how
     * many were assigned and names every household that was not, with its own
     * reason. Only a refusal of the WHOLE run throws.
     */
    assignPartner: (partnerRef: string, households: AssignHousehold[]) =>
        call<AssignResult>('/assign-partner', {
            method: 'POST',
            body: JSON.stringify({
                partner_ref: partnerRef,
                household_ids: households.map((h) => h.internal_record_id),
            }),
        }),

    assignProgramme: (
        partnerRef: string,
        programmeCode: string,
        households: AssignHousehold[],
    ) =>
        call<AssignResult>('/assign-programme', {
            method: 'POST',
            body: JSON.stringify({
                partner_ref: partnerRef,
                programme_code: programmeCode,
                household_ids: households.map((h) => h.internal_record_id),
            }),
        }),
};
