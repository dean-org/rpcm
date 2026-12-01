import 'server-only';
import { NextRequest, NextResponse } from 'next/server';

import { getBackendConfig } from '@/app/api/_lib/backend-config';
import { requireAuth } from '@/app/api/_lib/requireAuth';

/**
 * Pass-through to the registry extension's staged-import API.
 *
 * NOT proxyToBackend: that helper forces POST, wraps the body in the
 * G2PRequest envelope and reads the reply as JSON. A GET of a table, a
 * multipart upload and a text/csv download each break on one of those. This
 * forwards the method, the body and the status unchanged, and adds the one
 * thing the browser cannot: the staff session, from the httpOnly cookies.
 *
 * The extension mounts these routes on the same staff API this UI already
 * talks to (`BACKEND_API_URL`), so there is no new host, no CORS and no
 * second session to keep.
 */

const BACKEND_PREFIX = '/rpcms-household-import';

// A path segment is a name or an id, never a traversal. Anything else is
// refused here rather than sent on: this is a catch-all route, and the one
// thing it must not do is let a crafted path address a different API.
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
            { error: 'Not a valid import path.' },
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
        // The upload is multipart, and its boundary lives in the content-type
        // the browser set. Forward the bytes and that header verbatim; parsing
        // and re-encoding the form would lose the boundary.
        const contentType = req.headers.get('content-type');
        delete headers['Content-Type'];
        delete headers['content-type'];
        if (contentType) headers['Content-Type'] = contentType;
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

    const type = upstream.headers.get('content-type') ?? '';

    // The CSV template comes back as a file and is handed to the browser as
    // one, with the filename the API chose.
    if (type.includes('text/csv')) {
        const disposition =
            upstream.headers.get('content-disposition') ??
            'attachment; filename="refugee_household_import_template.csv"';
        return new NextResponse(await upstream.arrayBuffer(), {
            status: upstream.status,
            headers: { 'Content-Type': 'text/csv; charset=utf-8', 'Content-Disposition': disposition },
        });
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

export async function DELETE(
    req: NextRequest,
    context: { params: Promise<{ path: string[] }> },
) {
    return forward(req, context);
}
