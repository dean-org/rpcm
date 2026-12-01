'use client';

import { useCallback, useEffect, useRef, useState } from 'react';
import { Download, Upload } from 'lucide-react';
import { toast } from 'react-toastify';

import { BreadcrumbBar, DataTable } from '@/components/shared';
import type { ColumnDef } from '@/components/shared/entity-list/types';
import { useRouter } from '@/i18n/navigation';

import { ImportApiError, importApi } from '@/features/rpcms-import/api';
import {
    BATCH_STATE_LABEL,
    BATCH_STATE_TONE,
    formatWhen,
    useLabel,
} from '@/features/rpcms-import/labels';
import type { BatchSummary } from '@/features/rpcms-import/types';

/**
 * Household imports: the uploads, and the two buttons that start one.
 *
 * Nothing is registered from this screen. An upload is checked and staged, and
 * the batch screen is where it is taken the rest of the way.
 */
export default function RpcmsImportListPage() {
    const label = useLabel();
    const router = useRouter();

    const [batches, setBatches] = useState<BatchSummary[] | null>(null);
    const [busy, setBusy] = useState(false);
    const fileInput = useRef<HTMLInputElement>(null);

    const load = useCallback(async () => {
        try {
            setBatches(await importApi.batches());
        } catch (error) {
            setBatches([]);
            toast.error(
                error instanceof ImportApiError
                    ? error.message
                    : label('rpcms_import_load_failed', 'The imports could not be loaded.'),
            );
        }
    }, [label]);

    useEffect(() => {
        void load();
    }, [load]);

    const downloadTemplate = async () => {
        try {
            await importApi.downloadTemplate();
        } catch (error) {
            toast.error(
                error instanceof ImportApiError
                    ? error.message
                    : label('rpcms_import_template_failed', 'The template could not be downloaded.'),
            );
        }
    };

    const onFile = async (event: React.ChangeEvent<HTMLInputElement>) => {
        const file = event.target.files?.[0];
        event.target.value = '';
        if (!file) return;

        setBusy(true);
        try {
            const summary = await importApi.upload(file);
            // A refused file is still a batch with its reasons stored, so the
            // officer is taken to it either way rather than being shown a toast
            // and left with nowhere to look.
            router.push(`/rpcms-import/${summary.batch_id}`);
        } catch (error) {
            toast.error(
                error instanceof ImportApiError
                    ? error.message
                    : label('rpcms_import_upload_failed', 'The file could not be uploaded.'),
            );
        } finally {
            setBusy(false);
        }
    };

    const columns: ColumnDef<BatchSummary>[] = [
        {
            key: 'file_name',
            header: label('rpcms_import_file', 'File'),
            getValue: (row) => row.file_name,
        },
        {
            key: 'uploaded_at',
            header: label('rpcms_import_uploaded', 'Uploaded'),
            getValue: (row) => row.uploaded_at ?? '',
            render: (row) => (
                <span className="whitespace-nowrap">
                    {formatWhen(row.uploaded_at)}
                    <span className="block text-[12px] text-neutral-first/50">
                        {row.uploaded_by ?? '-'}
                    </span>
                </span>
            ),
        },
        {
            key: 'state',
            header: label('rpcms_import_state', 'State'),
            getValue: (row) => row.state,
            render: (row) => (
                <span className={`whitespace-nowrap font-medium ${BATCH_STATE_TONE[row.state]}`}>
                    {label(BATCH_STATE_LABEL[row.state].key, BATCH_STATE_LABEL[row.state].label)}
                </span>
            ),
        },
        {
            key: 'households_total',
            header: label('rpcms_import_households', 'Households'),
            getValue: (row) => row.households_total,
        },
        {
            key: 'auth_yes',
            header: label('rpcms_import_auth_yes', 'Authenticated'),
            getValue: (row) => row.auth_yes,
        },
        {
            key: 'submitted',
            header: label('rpcms_import_submitted', 'Sent for approval'),
            getValue: (row) => row.submitted,
        },
        {
            key: 'next_step',
            header: label('rpcms_import_next', 'Next step'),
            sortable: false,
            render: (row) => (
                <span className="block min-w-72 max-w-120 whitespace-normal text-[13px] leading-snug text-neutral-first/70">
                    {row.next_step}
                </span>
            ),
        },
    ];

    return (
        <div className="min-h-screen bg-secondary-first">
            <div className="flex min-h-17.5 w-full min-w-0 items-center py-2">
                <div className="flex w-full min-w-0 flex-wrap items-start gap-x-3 gap-y-2 px-3 sm:justify-between sm:px-6 lg:px-7.5">
                    <div className="flex min-w-0 items-start sm:flex-1">
                        <BreadcrumbBar
                            breadcrumb={[
                                {
                                    label: label(
                                        'rpcms_import_title',
                                        'Household imports',
                                    ),
                                },
                            ]}
                        />
                    </div>
                    <div className="flex flex-wrap items-center gap-2">
                        <button
                            type="button"
                            onClick={() => void downloadTemplate()}
                            className="flex h-10 items-center gap-2 rounded-[8px] border border-secondary-second bg-neutral-second px-4 text-[14px] font-medium text-neutral-first"
                        >
                            <Download size={16} />
                            {label('rpcms_import_download_template', 'Download CSV template')}
                        </button>
                        <button
                            type="button"
                            disabled={busy}
                            onClick={() => fileInput.current?.click()}
                            className="flex h-10 items-center gap-2 rounded-[8px] bg-primary-second px-4 text-[14px] font-medium text-neutral-second disabled:opacity-40"
                        >
                            <Upload size={16} />
                            {busy
                                ? label('rpcms_import_checking', 'Checking the file…')
                                : label('rpcms_import_upload', 'Upload a CSV')}
                        </button>
                        <input
                            ref={fileInput}
                            type="file"
                            accept=".csv,text/csv"
                            className="hidden"
                            onChange={(event) => void onFile(event)}
                        />
                    </div>
                </div>
            </div>

            <div className="mx-3 mb-15 sm:mx-6 lg:mx-7.5">
                {/* The four steps a file goes through, in the words of the
                    buttons that do them. This replaced one dense paragraph
                    that said the same thing in 70 words. */}
                <ol className="grid gap-3 rounded-[10px] bg-neutral-second px-4 py-4 sm:grid-cols-4">
                    {[
                        [
                            label('rpcms_import_step1', 'Upload a CSV'),
                            label('rpcms_import_step1_hint', 'One line per person. Your own column names are fine.'),
                        ],
                        [
                            label('rpcms_import_step2', 'Match the columns'),
                            label('rpcms_import_step2_hint', 'Already suggested. Every line is checked against the form.'),
                        ],
                        [
                            label('rpcms_import_step3', 'Authenticate with ProGres v4'),
                            label('rpcms_import_step3_hint', 'One household at a time. Only yes or no comes back.'),
                        ],
                        [
                            label('rpcms_import_step4', 'Register for approval'),
                            label('rpcms_import_step4_hint', 'Then assign each household to a partner and a programme.'),
                        ],
                    ].map(([title, hint], i) => (
                        <li key={title} className="flex gap-3">
                            <span className="flex size-6 shrink-0 items-center justify-center rounded-full bg-primary-second/15 text-[13px] font-medium text-primary-second">
                                {i + 1}
                            </span>
                            <span>
                                <span className="block text-[14px] font-medium text-neutral-first">
                                    {title}
                                </span>
                                <span className="block text-[12px] leading-snug text-neutral-first/55">
                                    {hint}
                                </span>
                            </span>
                        </li>
                    ))}
                </ol>

                <div className="mt-3 overflow-hidden rounded-[10px] bg-neutral-second">
                    {batches === null ? (
                        <div className="px-4 py-10 text-center text-[14px] text-neutral-first/50">
                            {label('loading', 'Loading')}
                        </div>
                    ) : batches.length === 0 ? (
                        <div className="px-4 py-12 text-center">
                            <div className="text-[15px] font-medium text-neutral-first">
                                {label('rpcms_import_none_yet', 'No files imported yet')}
                            </div>
                            <p className="mx-auto mt-1 max-w-120 text-[13px] text-neutral-first/55">
                                {label(
                                    'rpcms_import_none_yet_hint',
                                    'Upload a CSV to start. If you do not have one, download the template - it shows the layout with two example households.',
                                )}
                            </p>
                        </div>
                    ) : (
                        <DataTable
                            items={batches}
                            columns={columns}
                            onRowClick={(row) =>
                                router.push(`/rpcms-import/${row.batch_id}`)
                            }
                        />
                    )}
                </div>
            </div>
        </div>
    );
}
