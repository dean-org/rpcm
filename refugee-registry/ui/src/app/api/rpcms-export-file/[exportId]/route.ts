import 'server-only';
import { NextRequest, NextResponse } from 'next/server';

import { getBackendConfig } from '@/app/api/_lib/backend-config';
import { createBackendRequest } from '@/app/api/_lib/backend-request';
import { requireAuth } from '@/app/api/_lib/requireAuth';

/**
 * Download a finished register export through the UI server.
 *
 * The platform's export link points at MinIO by its in-network name
 * (`http://minio:9000/...`), which a browser cannot reach - see the overlay of
 * /api/register/get-export-queue-records, which sends the browser here
 * instead.
 *
 * THE LINK IS NEVER TAKEN FROM THE BROWSER. Only the export id comes in. The
 * MinIO link is looked up in the backend's own list of THIS user's exports
 * (`get_export_queue_records` is scoped to the logged-in user and returns a
 * link only for a completed export whose link has not expired), so this route
 * cannot be used to fetch an arbitrary URL or someone else's export.
 */

// Export ids are UUIDs; anything else is refused before any call is made.
const EXPORT_ID = /^[0-9a-fA-F-]{8,64}$/;
const PAGE_SIZE = 100;
const MAX_PAGES = 20;

type QueueRecord = { export_id?: string; file_presigned_url?: string | null };

function refuse(status: number, message: string) {
    // Opened in a new tab, so plain text reads better than JSON.
    return new NextResponse(message, {
        status,
        headers: { 'Content-Type': 'text/plain; charset=utf-8' },
    });
}

async function findLink(
    req: NextRequest,
    headers: Record<string, string>,
    exportId: string,
): Promise<string | null> {
    const { backendApiUrl } = getBackendConfig();
    const url = `${backendApiUrl.replace(/\/$/, '')}/register-data/get_export_queue_records`;
    const origin = req.nextUrl.origin;

    for (let page = 1; page <= MAX_PAGES; page += 1) {
        const response = await fetch(url, {
            method: 'POST',
            headers: { ...headers, 'Content-Type': 'application/json' },
            body: JSON.stringify(
                createBackendRequest(
                    {
                        pagination_request: { current_page: page, page_size: PAGE_SIZE },
                        request_payload: {},
                    },
                    origin,
                ),
            ),
        });
        if (!response.ok) return null;
        const body = await response.json().catch(() => null);
        if (body?.response_header?.response_status === 'ERROR') return null;

        const records: QueueRecord[] = body?.response_body?.response_payload ?? [];
        const match = records.find((r) => r.export_id === exportId);
        if (match) return match.file_presigned_url ?? null;

        const pages = body?.response_body?.pagination_response?.number_of_pages ?? 0;
        if (page >= pages || records.length === 0) return null;
    }
    return null;
}

export async function GET(
    req: NextRequest,
    context: { params: Promise<{ exportId: string }> },
) {
    const auth = requireAuth(req);
    if (auth instanceof NextResponse) return auth;

    const { exportId } = await context.params;
    if (!EXPORT_ID.test(exportId ?? '')) {
        return refuse(400, 'Not a valid export.');
    }

    let link: string | null;
    try {
        link = await findLink(req, auth.backendHeaders, exportId);
    } catch {
        return refuse(503, 'The registry API could not be reached. Try again.');
    }
    if (!link) {
        return refuse(
            404,
            'This export is not ready, has expired, or is not yours. ' +
                'Open the export list again and download it from there.',
        );
    }

    let file: Response;
    try {
        file = await fetch(link);
    } catch {
        return refuse(503, 'The file store could not be reached. Try again.');
    }
    if (!file.ok || !file.body) {
        return refuse(
            502,
            `The file store refused the download (${file.status}). ` +
                'The link may have expired: export again.',
        );
    }

    // The object is stored as <export_id>.<ext>; keep the extension.
    const objectName = new URL(link).pathname.split('/').pop() ?? '';
    const extension = objectName.includes('.') ? objectName.split('.').pop() : 'bin';
    const filename = `register-export-${exportId}.${extension}`;

    const headers = new Headers({
        'Content-Type': file.headers.get('content-type') ?? 'application/octet-stream',
        'Content-Disposition': `attachment; filename="${filename}"`,
        'Cache-Control': 'no-store',
    });
    const length = file.headers.get('content-length');
    if (length) headers.set('Content-Length', length);

    return new NextResponse(file.body, { status: 200, headers });
}
