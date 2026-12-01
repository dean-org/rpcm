'use client';

import { useCallback, useEffect, useMemo, useState } from 'react';
import { toast } from 'react-toastify';

import { ImportApiError, importApi } from '../api';
import Select from '@/features/rpcms-assign/components/Select';

import { useLabel } from '../labels';
import type { BatchSummary, ColumnsView } from '../types';

const UNMAPPED = '';

/**
 * Match the file's columns to the form's fields.
 *
 * The file is whatever the partner already had, so nothing here assumes a
 * column name. The FIELDS come from the intake form itself, which is what the
 * rows are validated against once a mapping is applied - so this panel is the
 * whole reason an arbitrary spreadsheet can be imported at all.
 *
 * A mapping is suggested on upload (by field name, then by label) and reused
 * outright when a file with these exact headers has been matched before, so
 * the usual case is reading it and pressing Apply.
 */
export default function ColumnMapper({
    summary,
    onApplied,
}: {
    summary: BatchSummary;
    onApplied: (next: BatchSummary) => void;
}) {
    const label = useLabel();

    const [view, setView] = useState<ColumnsView | null>(null);
    const [mapping, setMapping] = useState<Record<string, string | null>>({});
    const [remember, setRemember] = useState(true);
    const [applying, setApplying] = useState(false);
    const [loadError, setLoadError] = useState<string | null>(null);
    // Once applied, the mapping is a settled fact and the work moves on to the
    // tables below. Left open it filled half the screen with dropdowns nobody
    // needed to touch, so it folds to one line and opens on request.
    const [open, setOpen] = useState(!summary.columns_matched);

    const load = useCallback(async () => {
        setLoadError(null);
        try {
            const next = await importApi.columns(summary.batch_id);
            setView(next);
            setMapping(next.mapping ?? {});
        } catch (error) {
            setLoadError(
                error instanceof ImportApiError
                    ? error.message
                    : label('rpcms_import_columns_failed', 'The file\'s columns could not be read.'),
            );
        }
    }, [summary.batch_id, label]);

    useEffect(() => {
        void load();
    }, [load]);

    // A column may fill only one field, so a column already in use is not
    // offered again - picking it twice is a mistake the panel can simply not
    // allow, rather than report afterwards.
    const takenBy = useMemo(() => {
        const out: Record<string, string> = {};
        Object.entries(mapping).forEach(([fieldId, column]) => {
            if (column) out[column] = fieldId;
        });
        return out;
    }, [mapping]);

    const missing = (view?.fields ?? []).filter(
        (field) => field.required && !mapping[field.field_id],
    );

    const apply = async () => {
        setApplying(true);
        try {
            const next = await importApi.applyColumns(summary.batch_id, mapping, remember);
            onApplied(next);
            setOpen(false);
            toast.success(
                label('rpcms_import_columns_applied', 'Columns matched and the file checked'),
            );
            void load();
        } catch (error) {
            toast.error(
                error instanceof ImportApiError
                    ? error.message
                    : label('rpcms_import_columns_apply_failed', 'The columns could not be matched.'),
            );
        } finally {
            setApplying(false);
        }
    };

    const sampleFor = (column: string | null) => {
        if (!column || !view) return '';
        return (view.sample ?? [])
            .map((row) => row[column])
            .filter((value) => value !== undefined && value !== '')
            .slice(0, 3)
            .join(' · ');
    };

    if (loadError) {
        return (
            <div className="rounded-[10px] border border-toast-failed/40 bg-toast-failed/5 px-4 py-3 text-[13px] text-neutral-first/80">
                {loadError}
                <button type="button" onClick={() => void load()} className="ml-2 underline">
                    {label('rpcms_import_retry', 'Try again')}
                </button>
            </div>
        );
    }

    if (!view) {
        return (
            <div className="px-4 py-6 text-[14px] text-neutral-first/50">
                {label('loading', 'Loading')}
            </div>
        );
    }

    const unused = view.headers.filter((header) => !takenBy[header]);
    const matchedCount = view.fields.filter((field) => mapping[field.field_id]).length;

    if (summary.columns_matched && !open) {
        return (
            <div className="flex flex-wrap items-center justify-between gap-3">
                <div>
                    <div className="text-[15px] font-medium text-neutral-first">
                        {label('rpcms_import_columns_title_done', 'Columns matched')}
                    </div>
                    <p className="mt-0.5 text-[13px] text-neutral-first/60">
                        {matchedCount} {label('rpcms_import_of', 'of')} {view.fields.length}{' '}
                        {label('rpcms_import_fields_filled', 'form fields filled from this file')}
                        {unused.length
                            ? ` · ${label('rpcms_import_not_used', 'not used')}: ${unused.join(', ')}`
                            : ''}
                    </p>
                </div>
                <button
                    type="button"
                    onClick={() => setOpen(true)}
                    className="h-9 rounded-[8px] border border-secondary-second px-3 text-[13px] font-medium text-neutral-first"
                >
                    {label('rpcms_import_change_columns', 'Change the matching')}
                </button>
            </div>
        );
    }

    return (
        <div className="rounded-[10px] border border-secondary-second px-4 py-4">
            <div className="text-[15px] font-medium text-neutral-first">
                {label('rpcms_import_columns_title', 'Match the file\'s columns')}
            </div>
            <p className="mt-1 max-w-240 text-[13px] leading-snug text-neutral-first/60">
                {label(
                    'rpcms_import_columns_help',
                    'Your file keeps its own column names. For each field of the form, pick the column that fills it. The suggestion is already filled in — check it, then press Apply.',
                )}
            </p>

            {summary.columns_matched ? (
                <p className="mt-2 text-[13px] text-neutral-first/60">
                    {label(
                        'rpcms_import_columns_done',
                        'Already matched. Changing it below re-checks every row from the file again.',
                    )}
                </p>
            ) : null}

            <div className="mt-3 overflow-x-auto">
                <table className="w-full border-collapse text-[14px]">
                    <thead>
                        <tr className="text-left text-neutral-first/60">
                            <th className="border-b border-secondary-second py-2 pr-4 font-medium">
                                {label('rpcms_import_form_field', 'Field on the form')}
                            </th>
                            <th className="border-b border-secondary-second py-2 pr-4 font-medium">
                                {label('rpcms_import_file_column', 'Column in the file')}
                            </th>
                            <th className="border-b border-secondary-second py-2 font-medium">
                                {label('rpcms_import_sample', 'Values in that column')}
                            </th>
                        </tr>
                    </thead>
                    <tbody>
                        {view.fields.map((field) => {
                            const chosen = mapping[field.field_id] ?? null;
                            const isMissing = field.required && !chosen;
                            return (
                                <tr key={field.field_id} className="align-top">
                                    <td className="border-b border-secondary-second py-2 pr-4">
                                        <span className="font-medium text-neutral-first">
                                            {field.label}
                                        </span>
                                        {field.required ? (
                                            <span className="ml-1 text-toast-failed">*</span>
                                        ) : null}
                                        {field.is_member ? (
                                            <span className="block text-[12px] text-neutral-first/45">
                                                {label('rpcms_import_per_member', 'one per person')}
                                            </span>
                                        ) : null}
                                    </td>
                                    <td className="border-b border-secondary-second py-2 pr-4">
                                        <Select
                                            value={chosen ?? UNMAPPED}
                                            onChange={(event) =>
                                                setMapping((current) => ({
                                                    ...current,
                                                    [field.field_id]: event.target.value || null,
                                                }))
                                            }
                                            invalid={isMissing}
                                            className="min-w-56"
                                        >
                                            <option value={UNMAPPED}>
                                                {field.required
                                                    ? label('rpcms_import_pick_column', '— choose a column —')
                                                    : label('rpcms_import_not_mapped', '— not in this file —')}
                                            </option>
                                            {view.headers.map((header) => {
                                                const owner = takenBy[header];
                                                return (
                                                    <option
                                                        key={header}
                                                        value={header}
                                                        disabled={Boolean(owner) && owner !== field.field_id}
                                                    >
                                                        {header}
                                                        {owner && owner !== field.field_id ? ' (already used)' : ''}
                                                    </option>
                                                );
                                            })}
                                        </Select>
                                    </td>
                                    <td className="border-b border-secondary-second py-2 text-[13px] text-neutral-first/60">
                                        {sampleFor(chosen) || '—'}
                                    </td>
                                </tr>
                            );
                        })}
                    </tbody>
                </table>
            </div>

            {unused.length ? (
                <p className="mt-3 text-[13px] text-neutral-first/55">
                    {label('rpcms_import_unused_columns', 'Columns not used')}: {unused.join(', ')}
                </p>
            ) : null}

            <p className="mt-1 text-[13px] text-neutral-first/55">
                {label(
                    'rpcms_import_assigned_later',
                    'The programme and the registering partner are never taken from the file. They are assigned after approval, on the household assignment screens.',
                )}
            </p>

            {missing.length ? (
                <p className="mt-2 text-[13px] text-toast-failed">
                    {label('rpcms_import_columns_missing', 'Still to match')}:{' '}
                    {missing.map((field) => field.label).join(', ')}
                </p>
            ) : null}

            <div className="mt-3 flex flex-wrap items-center gap-3">
                {summary.columns_matched ? (
                    <button
                        type="button"
                        onClick={() => {
                            setMapping(view.mapping ?? {});
                            setOpen(false);
                        }}
                        className="h-10 rounded-[8px] border border-secondary-second px-4 text-[14px] font-medium text-neutral-first"
                    >
                        {label('rpcms_import_keep_columns', 'Keep as it is')}
                    </button>
                ) : null}
                <button
                    type="button"
                    onClick={() => void apply()}
                    disabled={applying || missing.length > 0}
                    className="h-10 rounded-[8px] bg-primary-second px-5 text-[14px] font-medium text-neutral-second disabled:opacity-40"
                >
                    {applying
                        ? label('rpcms_import_checking', 'Checking the file…')
                        : label('rpcms_import_apply_columns', 'Apply and check the file')}
                </button>
                <label className="flex items-center gap-2 text-[13px] text-neutral-first/70">
                    <input
                        type="checkbox"
                        checked={remember}
                        onChange={(event) => setRemember(event.target.checked)}
                        className="size-4 accent-primary-second"
                    />
                    {label(
                        'rpcms_import_remember',
                        'Remember this for the next file with the same columns',
                    )}
                </label>
            </div>
        </div>
    );
}
