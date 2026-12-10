import { NextRequest } from "next/server";
import { proxyToBackend } from "@/app/api/_lib/backend-proxy";

/**
 * RPCMS OVERLAY - replaces the platform's file of the same path.
 *
 * Identical to upstream except for `file_presigned_url`. The platform signs
 * that link for the address its services use for MinIO (`http://minio:9000`
 * in this stack): a name that exists only inside Docker. The register's
 * *Download* button opens it in the browser, which cannot resolve it, so every
 * finished export failed to download. The address cannot be rewritten in the
 * link either - the signature covers the host.
 *
 * So the browser gets a same-origin link instead, to
 * /api/rpcms-export-file/<export_id>, and that route fetches the file from
 * MinIO inside the network. Only exports the backend lists for this user, and
 * only while their link is valid, get one: the backend already returns null
 * otherwise, and null stays null.
 */
export async function POST(req: NextRequest) {
    return proxyToBackend({
        req,
        targetEndpoint: "/register-data/get_export_queue_records",
        buildPayload: (body) => ({
            pagination_request: {
                current_page: body.current_page ?? 1,
                page_size: body.page_size ?? 20,
                sort_by: body.sort_by || null,
                filter_by: body.filter_by ?? "",
                search_text: body.search_text ?? "",
            },
            request_payload: {},
        }),
        transformResponse: (responseBody) => ({
            // RPCMS: same-origin download link instead of the in-network MinIO one.
            records: (responseBody.response_payload ?? []).map(
                (record: { export_id?: string; file_presigned_url?: string | null }) =>
                    record.file_presigned_url && record.export_id
                        ? {
                              ...record,
                              file_presigned_url:
                                  `/api/rpcms-export-file/${encodeURIComponent(record.export_id)}`,
                          }
                        : record,
            ),
            pagination: responseBody.pagination_response,
        }),
    });
}
