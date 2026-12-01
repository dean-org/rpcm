import 'server-only';
import { NextRequest, NextResponse } from 'next/server';

import { getBackendConfig } from '@/app/api/_lib/backend-config';
import { requireAuth } from '@/app/api/_lib/requireAuth';

/**
 * Pass-through to the registry extension's assignment API.
 *
 * The same shape as /api/rpcms-import's handler and for the same reason: NOT
 * proxyToBackend, which forces POST, wraps the body in the G2PRequest envelope
 * and unwraps the reply. These routes are plain JSON, and a GET of a filtered
 * table does not survive that. This forwards the method, the body and the
 * status unchanged and adds the one thing the browser cannot - the staff
 * session, from the httpOnly cookies.
 *
 * Simpler than the import's handler in one way: nothing here is multipart and
 * nothing comes back as a file, so there is no boundary to preserve and no
 * text/csv branch.
 */

const BACKEND_PREFIX = '/rpcms-assignment';

// A path segment is a name or a reference, never a traversal. This is a
// catch-all route, and the one thing it must not do is let a crafted path
// address a different API.
const SAFE_SEGMENT = /^[A-Za-z0-9_.-]+$/;

async function forward(
    req: NextRequest,
    context: { params: Promise<{ path: string[] }> },
) {
    const auth = requireAuth(req);
    if (auth instanceof NextResponse) return auth;

    const { path } = await context.params;
    const segments = path ?? [];
    if (segments.length === 0 || !segments.every((s) => SAFE_SEGMENT.test(s))) {
        return NextResponse.json(
            { error: 'Not a valid assignment path.' },
            { status: 400 },
        );
    }

    const { backendApiUrl } = getBackendConfig();
    const target =
        `${backendApiUrl.replace(/\/$/, '')}${BACKEND_PREFIX}/` +
        `${segments.map(encodeURIComponent).join('/')}${req.nextUrl.search}`;

    const headers: Record<string, string> = { ...auth.backendHeaders };
    let body: ArrayBuffer | undefined;
    if (req.method !== 'GET' && req.method !== 'DELETE') {
        body = await req.arrayBuffer();
        headers['Content-Type'] = 'application/json';
        if (body.byteLength === 0) body = undefined;
    }

    let upstream: Response;
    try {
        upstream = await fetch(target, { method: req.method, headers, body });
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

export async function GET(
    req: NextRequest,
    context: { params: Promise<{ path: string[] }> },
) {
    return forward(req, context);
}

export async function POST(
    req: NextRequest,
    context: { params: Promise<{ path: string[] }> },
) {
    return forward(req, context);
}
