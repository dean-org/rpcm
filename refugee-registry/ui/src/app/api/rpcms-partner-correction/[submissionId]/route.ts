import 'server-only';
import { NextRequest, NextResponse } from 'next/server';

import { getBackendConfig } from '@/app/api/_lib/backend-config';
import { requireAuth } from '@/app/api/_lib/requireAuth';

/**
 * Pass-through to the registry extension's "correct and resubmit" route
 * (22 Dec 2026). The same shape as /api/rpcms-assign's handler: forwards the
 * status and the JSON unchanged and adds the staff session from the httpOnly
 * cookies. One method, one path segment - a submission id - and nothing else
 * can be addressed through it.
 */

const BACKEND_PREFIX = '/rpcms-partner-correction';
const SUBMISSION_ID = /^[A-Za-z0-9-]+$/;

export async function POST(
    req: NextRequest,
    context: { params: Promise<{ submissionId: string }> },
) {
    const auth = requireAuth(req);
    if (auth instanceof NextResponse) return auth;

    const { submissionId } = await context.params;
    if (!submissionId || !SUBMISSION_ID.test(submissionId)) {
        return NextResponse.json({ error: 'Not a valid submission id.' }, { status: 400 });
    }

    const { backendApiUrl } = getBackendConfig();
    const target =
        `${backendApiUrl.replace(/\/$/, '')}${BACKEND_PREFIX}/${encodeURIComponent(submissionId)}`;

    let upstream: Response;
    try {
        upstream = await fetch(target, {
            method: 'POST',
            headers: { ...auth.backendHeaders, 'Content-Type': 'application/json' },
        });
    } catch {
        return NextResponse.json(
            { error: 'The registry API could not be reached.' },
            { status: 503 },
        );
    }

    const payload = await upstream.json().catch(() => ({
        error: `The registry API replied ${upstream.status}.`,
    }));
    return NextResponse.json(payload, { status: upstream.status });
}
