'use client';

import { useCallback, useEffect, useState } from 'react';
import { useParams } from 'next/navigation';
import { CheckCheck, RefreshCw, ShieldCheck, Square, Trash2, UserCheck } from 'lucide-react';
import { toast } from 'react-toastify';

import { BreadcrumbBar } from '@/components/shared';
import { Link, useRouter } from '@/i18n/navigation';

import { ImportApiError, importApi } from '@/features/rpcms-import/api';
import BatchStats from '@/features/rpcms-import/components/BatchStats';
import ColumnMapper from '@/features/rpcms-import/components/ColumnMapper';
import HouseholdTable from '@/features/rpcms-import/components/HouseholdTable';
import IssueList from '@/features/rpcms-import/components/IssueList';
import LineTable from '@/features/rpcms-import/components/LineTable';
import { useSequentialRun } from '@/features/rpcms-import/hooks/useSequentialRun';
import {
    BATCH_STATE_LABEL,
    BATCH_STATE_TONE,
    formatWhen,
    useLabel,
} from '@/features/rpcms-import/labels';
import type {
    BatchSummary,
    ImportHousehold,
    ImportLine,
} from '@/features/rpcms-import/types';

/** How many households the ProGres pass still has to ask about. */
const awaitingProgres = (summary: BatchSummary) => summary.awaiting_progres;

/**
 * How many are still waiting to be submitted. A household that failed to
 * submit is counted as tried: it stays submittable so it can be retried
 * deliberately, but the sequential pass must not keep retrying it by itself.
 */
const awaitingSubmit = (summary: BatchSummary) =>
    summary.auth_yes - summary.submitted - summary.submit_failed;

/** How many submitted households still have no approval decision. */
const awaitingApproval = (summary: BatchSummary) => summary.awaiting_approval;

export default function RpcmsImportBatchPage() {
    const label = useLabel();
    const router = useRouter();
    const params = useParams<{ batchId: string }>();
    const batchId = params.batchId;

    const [summary, setSummary] = useState<BatchSummary | null>(null);
    const [households, setHouseholds] = useState<ImportHousehold[]>([]);
    const [lines, setLines] = useState<ImportLine[]>([]);
    const [showAllLines, setShowAllLines] = useState(false);
    const [notFound, setNotFound] = useState(false);
    const [confirmDiscard, setConfirmDiscard] = useState(false);

    const progres = useSequentialRun();
    const submission = useSequentialRun();
    const approval = useSequentialRun();

    const loadTables = useCallback(
        async (allLines: boolean) => {
            const [nextHouseholds, nextLines] = await Promise.all([
                importApi.households(batchId),
                importApi.lines(batchId, !allLines),
            ]);
            setHouseholds(nextHouseholds);
            setLines(nextLines);
        },
        [batchId],
    );

    const load = useCallback(async () => {
        try {
            const next = await importApi.batch(batchId);
            setSummary(next);
            if (next.state !== 'REJECTED') await loadTables(showAllLines);
        } catch (error) {
            if (error instanceof ImportApiError && error.status === 404) {
                setNotFound(true);
                return;
            }
            toast.error(
                error instanceof ImportApiError
                    ? error.message
                    : label('rpcms_import_load_failed', 'The import could not be loaded.'),
            );
        }
    }, [batchId, label, loadTables, showAllLines]);

    useEffect(() => {
        void load();
        // Loading once per batch on purpose: a running pass refreshes the
        // tables itself after every household, and a poll on top of that would
        // fight it.
        // eslint-disable-next-line react-hooks/exhaustive-deps
    }, [batchId]);

    const runProgres = async () => {
        try {
            await progres.run(async () => {
                const next = await importApi.authenticate(batchId, 1);
                setSummary(next);
                await loadTables(showAllLines);
                return awaitingProgres(next);
            });
        } catch (error) {
            toast.error(
                error instanceof ImportApiError
                    ? error.message
                    : label('rpcms_import_auth_failed', 'The ProGres pass stopped.'),
            );
        }
    };

    const runSubmit = async () => {
        try {
            await submission.run(async () => {
                const next = await importApi.submit(batchId, 1);
                setSummary(next);
                await loadTables(showAllLines);
                return awaitingSubmit(next);
            });
        } catch (error) {
            toast.error(
                error instanceof ImportApiError
                    ? error.message
                    : label('rpcms_import_submit_failed_run', 'The submission pass stopped.'),
            );
        }
    };

    const runApprove = async () => {
        try {
            await approval.run(async () => {
                const next = await importApi.approve(batchId, 1);
                setSummary(next);
                await loadTables(showAllLines);
                return awaitingApproval(next);
            });
        } catch (error) {
            toast.error(
                error instanceof ImportApiError
                    ? error.message
                    : label('rpcms_import_approve_failed', 'The approval pass stopped.'),
            );
        }
    };

    const discard = async () => {
        try {
            await importApi.discard(batchId);
            toast.success(label('rpcms_import_discarded', 'The staged rows were discarded'));
            router.push('/rpcms-import');
        } catch (error) {
            toast.error(
                error instanceof ImportApiError
                    ? error.message
                    : label('rpcms_import_discard_failed', 'The batch could not be discarded.'),
            );
        }
    };

    const toggleLines = async () => {
        const next = !showAllLines;
        setShowAllLines(next);
        try {
            setLines(await importApi.lines(batchId, !next));
        } catch {
            // The toggle is a convenience; a failed reload leaves what is shown.
        }
    };

    if (notFound) {
        return (
            <div className="min-h-screen bg-secondary-first px-6 py-10">
                <p className="text-[15px] text-neutral-first">
                    {label('rpcms_import_gone', 'There is no import with that reference.')}
                </p>
            </div>
        );
    }

    if (!summary) {
        return (
            <div className="min-h-screen bg-secondary-first px-6 py-10 text-[14px] text-neutral-first/50">
                {label('loading', 'Loading')}
            </div>
        );
    }

    const rejected = summary.state === 'REJECTED';
    const discarded = summary.state === 'DISCARDED';
    const busy = progres.running || submission.running || approval.running;
    // Matched columns are the only thing ProGres waits for now. The programme
    // is assigned over the register after approval, on /rpcms-assign, and the
    // partners follow from each household's zone, so nothing here chooses them.
    const canAuthenticate =
        !rejected && !discarded && summary.columns_matched && awaitingProgres(summary) > 0;
    const canSubmit =
        !rejected && !discarded && summary.columns_matched && awaitingSubmit(summary) > 0;
    // A submitted household is not in the register until it is approved, which
    // is why the assignment screens show nothing until this is done.
    const canApprove = !rejected && !discarded && awaitingApproval(summary) > 0;
    // THE NEXT STEP IS THE FILLED BUTTON. The ProGres button used to be filled
    // orange even while it was disabled, and "Register for approval" - the one
    // thing left to do - only outlined, so the screen pointed at the wrong
    // button. Whatever the officer should press next is the one filled in.
    const nextAction: 'auth' | 'submit' | 'approve' | 'assign' | null = canAuthenticate
        ? 'auth'
        : canSubmit
          ? 'submit'
          : canApprove
            ? 'approve'
            : summary.approved > 0
              ? 'assign'
              : null;
    const tone = (action: 'auth' | 'submit' | 'approve' | 'assign') =>
        nextAction === action
            ? 'bg-primary-second px-4 text-[14px] font-medium text-neutral-second'
            : 'border border-secondary-second bg-neutral-second px-4 text-[14px] font-medium text-neutral-first';
    const stateLabel = BATCH_STATE_LABEL[summary.state];

    return (
        <div className="min-h-screen bg-secondary-first">
            <div className="flex min-h-17.5 w-full items-center py-2">
                <div className="flex w-full flex-wrap items-start gap-x-3 gap-y-2 px-3 sm:justify-between sm:px-6 lg:px-7.5">
                    <div className="flex min-w-0 items-start sm:flex-1">
                        <BreadcrumbBar
                            breadcrumb={[
                                {
                                    label: label('rpcms_import_title', 'Household imports'),
                                    href: '/rpcms-import',
                                },
                                { label: summary.file_name },
                            ]}
                        />
                    </div>
                    <div className="flex flex-wrap items-center gap-2">
                        <button
                            type="button"
                            onClick={() => void load()}
                            disabled={busy}
                            className="flex h-10 items-center gap-2 rounded-[8px] border border-secondary-second bg-neutral-second px-4 text-[14px] font-medium text-neutral-first disabled:opacity-40"
                        >
                            <RefreshCw size={16} />
                            {label('rpcms_import_refresh', 'Refresh')}
                        </button>

                        {progres.running ? (
                            <button
                                type="button"
                                onClick={progres.stop}
                                className="flex h-10 items-center gap-2 rounded-[8px] border border-toast-failed bg-neutral-second px-4 text-[14px] font-medium text-toast-failed"
                            >
                                <Square size={14} />
                                {label('rpcms_import_stop', 'Stop')} ({progres.done})
                            </button>
                        ) : (
                            <button
                                type="button"
                                onClick={() => void runProgres()}
                                disabled={!canAuthenticate || busy}
                                className={`flex h-10 items-center gap-2 rounded-[8px] disabled:opacity-40 ${tone('auth')}`}
                            >
                                <ShieldCheck size={16} />
                                {label('rpcms_import_run_progres', 'Authenticate with ProGres v4')}
                            </button>
                        )}

                        {submission.running ? (
                            <button
                                type="button"
                                onClick={submission.stop}
                                className="flex h-10 items-center gap-2 rounded-[8px] border border-toast-failed bg-neutral-second px-4 text-[14px] font-medium text-toast-failed"
                            >
                                <Square size={14} />
                                {label('rpcms_import_stop', 'Stop')} ({submission.done})
                            </button>
                        ) : (
                            <button
                                type="button"
                                onClick={() => void runSubmit()}
                                disabled={!canSubmit || busy}
                                className={`flex h-10 items-center gap-2 rounded-[8px] disabled:opacity-40 ${tone('submit')}`}
                            >
                                <UserCheck size={16} />
                                {label('rpcms_import_submit', 'Register for approval')}
                            </button>
                        )}

                        {/* RPCMS: the approval gate, decided here rather than
                            in the Tasks queue. Same decision, same record, same
                            AWE trail - taken by the officer who has just read
                            every row's checks on this screen. */}
                        {approval.running ? (
                            <button
                                type="button"
                                onClick={approval.stop}
                                className="flex h-10 items-center gap-2 rounded-[8px] border border-toast-failed bg-neutral-second px-4 text-[14px] font-medium text-toast-failed"
                            >
                                <Square size={14} />
                                {label('rpcms_import_stop', 'Stop')} ({approval.done})
                            </button>
                        ) : canApprove ? (
                            <button
                                type="button"
                                onClick={() => void runApprove()}
                                disabled={busy}
                                className={`flex h-10 items-center gap-2 rounded-[8px] disabled:opacity-40 ${tone('approve')}`}
                            >
                                <CheckCheck size={16} />
                                {label('rpcms_import_approve', 'Approve and register')}
                                {' '}({awaitingApproval(summary)})
                            </button>
                        ) : null}

                        {/* RPCMS: where the file ends and the coordination
                            decisions begin. Shown once households are actually
                            in the register - before approval there is nothing
                            for the assignment screens to see. */}
                        {summary.approved > 0 ? (
                            <Link
                                href="/rpcms-assign/programme"
                                className={`flex h-10 items-center gap-2 rounded-[8px] ${tone('assign')}`}
                            >
                                {label('rpcms_import_go_assign', 'Assign households to a programme')} →
                            </Link>
                        ) : null}

                        {discarded ? null : confirmDiscard ? (
                            <button
                                type="button"
                                onClick={() => void discard()}
                                className="flex h-10 items-center gap-2 rounded-[8px] bg-toast-failed px-4 text-[14px] font-medium text-neutral-second"
                            >
                                <Trash2 size={16} />
                                {label(
                                    'rpcms_import_discard_confirm',
                                    'Discard the staged rows?',
                                )}
                            </button>
                        ) : (
                            <button
                                type="button"
                                onClick={() => setConfirmDiscard(true)}
                                disabled={busy}
                                className="flex h-10 items-center gap-2 rounded-[8px] border border-secondary-second bg-neutral-second px-4 text-[14px] font-medium text-neutral-first/70 disabled:opacity-40"
                            >
                                <Trash2 size={16} />
                                {label('rpcms_import_discard', 'Discard')}
                            </button>
                        )}
                    </div>
                </div>
            </div>

            <div className="mx-3 mb-15 space-y-3 sm:mx-6 lg:mx-7.5">
                <div className="rounded-[10px] bg-neutral-second px-4 py-4">
                    <div className="flex flex-wrap items-center gap-x-3 gap-y-1">
                        <span className={`text-[14px] font-medium ${BATCH_STATE_TONE[summary.state]}`}>
                            {label(stateLabel.key, stateLabel.label)}
                        </span>
                        <span className="text-[13px] text-neutral-first/60">
                            {label('rpcms_import_uploaded', 'Uploaded')}{' '}
                            {formatWhen(summary.uploaded_at)}
                            {summary.uploaded_by ? ` · ${summary.uploaded_by}` : ''}
                        </span>
                        {summary.progres_is_mock ? (
                            <span className="rounded-[6px] border border-amber-500/50 bg-amber-500/10 px-2 py-0.5 text-[12px] font-medium text-amber-600">
                                {label('rpcms_import_mock_progres', 'MOCK ProGres v4')}
                            </span>
                        ) : null}
                    </div>
                    <p className="mt-2 text-[14px] leading-snug text-neutral-first">
                        <span className="font-medium">
                            {label('rpcms_import_next', 'Next step')}:{' '}
                        </span>
                        {summary.next_step}
                    </p>
                    {busy ? (
                        <p className="mt-1 text-[13px] text-neutral-first/60">
                            {label(
                                'rpcms_import_one_at_a_time',
                                'Working through the list one household at a time. You can stop at any point and carry on later.',
                            )}
                        </p>
                    ) : null}
                </div>

                {summary.file_errors.length > 0 ? (
                    <IssueList
                        issues={summary.file_errors}
                        title={
                            rejected
                                ? label(
                                    'rpcms_import_file_refused',
                                    'The file was refused and nothing was stored',
                                )
                                : label(
                                    'rpcms_import_file_notes',
                                    'Lines that belong to no household',
                                )
                        }
                    />
                ) : null}

                {rejected ? null : (
                    <>
                        {summary.columns_matched ? (
                            <div className="rounded-[10px] bg-neutral-second px-4 py-4">
                                <BatchStats summary={summary} />
                            </div>
                        ) : null}

                        {discarded ? null : (
                            <div className="rounded-[10px] bg-neutral-second px-4 py-4">
                                <ColumnMapper
                                    summary={summary}
                                    onApplied={(next) => {
                                        setSummary(next);
                                        void loadTables(showAllLines);
                                    }}
                                />
                            </div>
                        )}

                        {!summary.columns_matched ? null : (
                        <div className="overflow-hidden rounded-[10px] bg-neutral-second">
                            <div className="px-4 pt-4 text-[15px] font-medium text-neutral-first">
                                {label('rpcms_import_table_title', 'Households in this file')}
                            </div>
                            <p className="px-4 pb-2 pt-1 text-[13px] text-neutral-first/60">
                                {label(
                                    'rpcms_import_table_help',
                                    'In file order. The ProGres answer is only ever yes, no, or no answer, with its reference and the time - no refugee profile data is requested or kept.',
                                )}
                            </p>
                            <HouseholdTable rows={households} />
                        </div>
                        )}

                        {!summary.columns_matched ? null : (
                        <div className="overflow-hidden rounded-[10px] bg-neutral-second">
                            <div className="flex flex-wrap items-center justify-between gap-2 px-4 pt-4">
                                <div className="text-[15px] font-medium text-neutral-first">
                                    {label('rpcms_import_lines_title', 'The file, line by line')}
                                </div>
                                <button
                                    type="button"
                                    onClick={() => void toggleLines()}
                                    className="h-9 rounded-[8px] border border-secondary-second px-3 text-[13px] font-medium text-neutral-first"
                                >
                                    {showAllLines
                                        ? label('rpcms_import_show_problem_lines', 'Show only lines with problems')
                                        : label('rpcms_import_show_all_lines', 'Show every line')}
                                </button>
                            </div>
                            <div className="px-4 pb-2 pt-1 text-[13px] text-neutral-first/60">
                                {label('rpcms_import_lines_help', 'Line numbers are the lines of the uploaded file, with the header as line 1.')}
                            </div>
                            <LineTable rows={lines} />
                        </div>
                        )}
                    </>
                )}
            </div>
        </div>
    );
}
