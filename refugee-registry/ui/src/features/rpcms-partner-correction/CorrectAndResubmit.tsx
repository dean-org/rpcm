'use client';

import { useState } from 'react';
import { toast } from 'react-toastify';

import { useRouter } from '@/i18n/navigation';
import { useLabel } from '@/features/rpcms-assign/labels';
import { withCsrfHeaders } from '@/shared/utils/csrf';

/**
 * "Correct and resubmit" on a REJECTED partner registration (22 Dec 2026).
 *
 * The approval workflow can only approve, reject or abstain - it cannot send a
 * submission back - so a partner rejected for a wrong URSB or NGO Bureau
 * number used to be a dead end. This asks the registry for a NEW draft with
 * everything the partner typed copied over (or the correction already open)
 * and opens it for editing. The rejected submission is not changed.
 *
 * Drawn by the replaced IntakeFormSubmissionView, which decides when: only on
 * a rejected submission of the partner form, and only for a user who may edit
 * submissions.
 */

export const PARTNER_FORM_ID = 'refugee_ngo_partner_intake';

interface Props {
    submissionId: string;
    registerType: string;
}

interface CorrectionReply {
    submission_id: string;
    application_reference: string | null;
    reused: boolean;
    error?: string;
}

export default function CorrectAndResubmit({ submissionId, registerType }: Props) {
    const label = useLabel();
    const router = useRouter();
    const [busy, setBusy] = useState(false);

    const start = async () => {
        setBusy(true);
        try {
            const res = await fetch(
                `/api/rpcms-partner-correction/${encodeURIComponent(submissionId)}`,
                {
                    method: 'POST',
                    credentials: 'include',
                    headers: {
                        'Content-Type': 'application/json',
                        ...withCsrfHeaders('POST'),
                    },
                },
            );
            const reply = (await res.json().catch(() => null)) as CorrectionReply | null;
            if (!res.ok || !reply?.submission_id) {
                toast.error(reply?.error ?? `The registry replied ${res.status}.`);
                return;
            }
            toast.success(
                reply.reused
                    ? label('rpcms_correction_reused',
                        'A correction is already open for this registration. Opening it.')
                    : label('rpcms_correction_started',
                        'Correction started with everything copied. Fix it and submit.'),
            );
            router.push(`/intake-form/${registerType}/submission/${reply.submission_id}`);
        } catch {
            toast.error('The registry could not be reached.');
        } finally {
            setBusy(false);
        }
    };

    return (
        <div className="mt-4 flex flex-col gap-3 rounded-[10px] border border-secondary-second bg-neutral-second px-4 py-3 sm:flex-row sm:items-center sm:justify-between">
            <p className="text-[14px] text-neutral-first">
                {label('rpcms_correction_hint',
                    'This registration was rejected. Correct and resubmit starts a new draft '
                    + 'with everything copied, for you to fix and submit. This one stays as it is.')}
            </p>
            <button
                type="button"
                onClick={start}
                disabled={busy}
                className="h-9 shrink-0 rounded-[8px] bg-primary-second px-4 text-[14px] font-medium text-neutral-second disabled:opacity-50"
            >
                {busy
                    ? label('rpcms_correction_busy', 'Starting…')
                    : label('rpcms_correction_button', 'Correct and resubmit')}
            </button>
        </div>
    );
}
