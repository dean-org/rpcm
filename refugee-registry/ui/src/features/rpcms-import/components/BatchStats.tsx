'use client';

import { useLabel } from '../labels';
import type { BatchSummary } from '../types';

interface Tile {
    label: string;
    value: number;
    tone?: string;
    hint?: string;
}

/**
 * The counts, as the batch itself reports them. Every number here is derived
 * from the staged households on each read, never incremented, so the tiles and
 * the table below cannot disagree.
 *
 * FOUR TILES ALWAYS, THE REST ONLY WHEN THEY SAY SOMETHING. This used to be
 * eight tiles on every batch, most of them reading 0 - "Not authenticated 0",
 * "No answer 0", "Submitted 0" - so the one number that mattered had to be
 * hunted for. The four kept are the file's journey: how many households, how
 * many failed the checks, how many ProGres authenticated, how many were sent
 * for approval. A refusal, a ProGres silence, a submission failure or work
 * still waiting appears the moment there is one.
 */
export default function BatchStats({ summary }: { summary: BatchSummary }) {
    const label = useLabel();

    const tiles: Tile[] = [
        {
            label: label('rpcms_import_households', 'Households'),
            value: summary.households_total,
            hint: `${summary.lines_total} ${label('rpcms_import_lines_short', 'lines in the file')}`,
        },
        {
            label: label('rpcms_import_failed_checks', 'Failed the checks'),
            value: summary.households_invalid,
            tone: summary.households_invalid ? 'text-toast-failed' : undefined,
        },
        {
            label: label('rpcms_import_auth_yes', 'Authenticated'),
            value: summary.auth_yes,
            tone: summary.auth_yes ? 'text-toast-success' : undefined,
        },
        {
            label: label('rpcms_import_submitted', 'Sent for approval'),
            value: summary.submitted,
            tone: summary.submitted ? 'text-toast-success' : undefined,
        },
    ];

    // Approval is the step between "submitted" and "in the register", and it
    // is the one an officer kept missing: the assignment screens show nothing
    // until it is done. So these two appear as soon as there is anything to
    // approve, rather than only when non-zero like the rest.
    if (summary.submitted > 0) {
        tiles.push(
            {
                label: label('rpcms_import_awaiting_approval', 'Waiting for approval'),
                value: summary.awaiting_approval,
                tone: summary.awaiting_approval ? 'text-amber-500' : undefined,
                hint: label(
                    'rpcms_import_awaiting_approval_hint',
                    'Not in the register yet, so the assignment screens cannot see them.',
                ),
            },
            {
                label: label('rpcms_import_approved', 'Approved · in the register'),
                value: summary.approved,
                tone: summary.approved ? 'text-toast-success' : undefined,
            },
        );
    }

    const extra: Tile[] = [
        {
            label: label('rpcms_import_awaiting_progres', 'Waiting for ProGres'),
            value: summary.awaiting_progres,
        },
        {
            label: label('rpcms_import_auth_no', 'Not authenticated'),
            value: summary.auth_no,
            tone: 'text-toast-failed',
        },
        {
            label: label('rpcms_import_auth_unavailable', 'No answer from ProGres'),
            value: summary.auth_unavailable,
            tone: 'text-amber-500',
            hint: label(
                'rpcms_import_auth_unavailable_hint',
                'ProGres could not be reached. Not a refusal - run it again.',
            ),
        },
        {
            label: label('rpcms_import_submit_failed', 'Could not be sent'),
            value: summary.submit_failed,
            tone: 'text-toast-failed',
        },
        {
            label: label('rpcms_import_rejected', 'Rejected'),
            value: summary.rejected,
            tone: 'text-toast-failed',
        },
    ];

    const shown = [...tiles, ...extra.filter((tile) => tile.value > 0)];

    return (
        <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
            {shown.map((tile) => (
                <div
                    key={tile.label}
                    className="rounded-[10px] border border-secondary-second px-4 py-3"
                >
                    <div
                        className={`text-[24px] font-medium leading-tight ${
                            tile.tone ?? 'text-neutral-first'
                        }`}
                    >
                        {tile.value}
                    </div>
                    <div className="mt-0.5 text-[13px] text-neutral-first/70">
                        {tile.label}
                    </div>
                    {tile.hint ? (
                        <div className="mt-1 text-[11px] leading-snug text-neutral-first/45">
                            {tile.hint}
                        </div>
                    ) : null}
                </div>
            ))}
        </div>
    );
}
