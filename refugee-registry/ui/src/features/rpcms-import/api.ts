'use client';

import { withCsrfHeaders } from '@/shared/utils/csrf';

import type {
    BatchSummary,
    ColumnsView,
    ImportHousehold,
    ImportLine,
} from './types';

const ROOT = '/api/rpcms-import';

/** An error the screen can show as it came: the API writes these for people. */
export class ImportApiError extends Error {
    readonly status: number;

    constructor(message: string, status: number) {
        super(message);
        this.name = 'ImportApiError';
        this.status = status;
    }
}

async function call<T>(path: string, init?: RequestInit): Promise<T> {
    const method = (init?.method ?? 'GET').toUpperCase();
    const isForm = init?.body instanceof FormData;
    let res: Response;
    try {
        res = await fetch(`${ROOT}${path}`, {
            ...init,
            credentials: 'include',
            headers: isForm
                ? withCsrfHeaders(method, init?.headers)
                : withCsrfHeaders(method, {
                    'Content-Type': 'application/json',
                    ...((init?.headers as Record<string, string>) ?? {}),
                }),
        });
    } catch {
        throw new ImportApiError('The registry could not be reached.', 0);
    }

    const payload = await res.json().catch(() => null);
    if (!res.ok) {
        throw new ImportApiError(
            (payload as { error?: string } | null)?.error ??
                `The registry replied ${res.status}.`,
            res.status,
        );
    }
    return payload as T;
}

export const importApi = {
    batches: () => call<BatchSummary[]>('/batches'),

    batch: (batchId: string) => call<BatchSummary>(`/batches/${batchId}`),

    households: (batchId: string) =>
        call<ImportHousehold[]>(`/batches/${batchId}/households`),

    lines: (batchId: string, onlyInvalid = false) =>
        call<ImportLine[]>(
            `/batches/${batchId}/lines?only_invalid=${onlyInvalid ? 'true' : 'false'}`,
        ),

    /** The file's columns, the form's fields, and the mapping so far. */
    columns: (batchId: string) => call<ColumnsView>(`/batches/${batchId}/columns`),

    /**
     * Match the columns and run the form's rules over every row. Re-runnable
     * until something has been submitted, so a mapping corrected after seeing
     * the first errors simply replaces the last one.
     */
    applyColumns: (batchId: string, mapping: Record<string, string | null>,
                   remember = true) =>
        call<BatchSummary>(`/batches/${batchId}/columns`, {
            method: 'POST',
            body: JSON.stringify({ mapping, remember }),
        }),

    /**
     * Upload and stage. A file refused at file level comes back 422 WITH a
     * summary, because the reasons are the useful part - so 422 is a result
     * here, not a thrown error.
     */
    upload: async (file: File): Promise<BatchSummary> => {
        const form = new FormData();
        form.append('file', file);
        let res: Response;
        try {
            res = await fetch(`${ROOT}/upload`, {
                method: 'POST',
                credentials: 'include',
                headers: withCsrfHeaders('POST'),
                body: form,
            });
        } catch {
            throw new ImportApiError('The registry could not be reached.', 0);
        }
        const payload = await res.json().catch(() => null);
        if (res.status === 422 && payload && 'batch_id' in payload) {
            return payload as BatchSummary;
        }
        if (!res.ok) {
            throw new ImportApiError(
                (payload as { error?: string } | null)?.error ??
                    `The upload was refused (${res.status}).`,
                res.status,
            );
        }
        return payload as BatchSummary;
    },

    /** `limit` is how many households this call may do. The screen passes 1. */
    authenticate: (batchId: string, limit: number) =>
        call<BatchSummary>(
            `/batches/${batchId}/authenticate?limit=${limit}`,
            { method: 'POST' },
        ),

    submit: (batchId: string, limit: number) =>
        call<BatchSummary>(`/batches/${batchId}/submit?limit=${limit}`, {
            method: 'POST',
        }),

    /**
     * Approve the batch's submissions without leaving this screen. The gate is
     * not skipped: this is the same decision, taken by the officer who has the
     * evidence in front of them, and recorded by AWE against their own name.
     */
    approve: (batchId: string, limit: number) =>
        call<BatchSummary>(`/batches/${batchId}/approve?limit=${limit}`, {
            method: 'POST',
        }),

    discard: (batchId: string) =>
        call<BatchSummary>(`/batches/${batchId}`, { method: 'DELETE' }),

    /** The blank CSV, straight from the API that defines the contract. */
    downloadTemplate: async (): Promise<void> => {
        const res = await fetch(`${ROOT}/template`, { credentials: 'include' });
        if (!res.ok) {
            throw new ImportApiError(
                'The template could not be downloaded.',
                res.status,
            );
        }
        const blob = await res.blob();
        const url = URL.createObjectURL(blob);
        const link = document.createElement('a');
        link.href = url;
        link.download = 'refugee_household_import_template.csv';
        document.body.appendChild(link);
        link.click();
        link.remove();
        URL.revokeObjectURL(url);
    },
};
