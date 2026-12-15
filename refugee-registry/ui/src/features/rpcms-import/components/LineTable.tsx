'use client';

import { DataTable } from '@/components/shared';
import type { ColumnDef } from '@/components/shared/entity-list/types';

import { PROGRES_ANSWER, useLabel } from '../labels';
import type { ImportLine } from '../types';

/**
 * One row per line of the uploaded file: the people, which cell was wrong, and
 * - since every person has their own ProGres ID - whether they are registered
 * with their household or left out, and why.
 */
export default function LineTable({ rows }: { rows: ImportLine[] }) {
    const label = useLabel();

    const columns: ColumnDef<ImportLine>[] = [
        {
            key: 'line',
            header: label('rpcms_import_line', 'Line'),
            getValue: (row) => row.line,
        },
        {
            key: 'progres_id',
            header: label('rpcms_import_household', 'Household'),
            getValue: (row) => row.progres_id ?? '-',
        },
        {
            key: 'individual_progres_id',
            header: label('rpcms_import_id', 'ID'),
            getValue: (row) => row.individual_progres_id ?? '-',
            render: (row) =>
                row.individual_progres_id ? (
                    <span className="font-medium">{row.individual_progres_id}</span>
                ) : (
                    <span className="text-neutral-first/40">
                        {label('rpcms_import_no_id', 'none')}
                    </span>
                ),
        },
        {
            key: 'member_name',
            header: label('rpcms_import_member_name', 'Name'),
            getValue: (row) => row.member_name ?? '-',
        },
        {
            key: 'sex',
            header: label('rpcms_import_sex', 'Sex'),
            getValue: (row) => row.sex ?? '-',
        },
        {
            key: 'age',
            header: label('rpcms_import_age', 'Age'),
            getValue: (row) => row.age ?? '-',
        },
        {
            key: 'relationship_to_head',
            header: label('rpcms_import_relationship', 'Relationship'),
            getValue: (row) => row.relationship_to_head ?? '-',
        },
        {
            key: 'progres_outcome',
            header: label('rpcms_import_progres_answer', 'ProGres answer'),
            getValue: (row) => row.progres_outcome ?? '-',
            render: (row) => {
                if (!row.progres_outcome) return <span className="text-neutral-first/40">-</span>;
                const answer = PROGRES_ANSWER[row.progres_outcome];
                return (
                    <span className="block">
                        <span className={`font-medium ${answer?.tone ?? ''}`}>
                            {answer ? label(answer.key, answer.label) : row.progres_outcome}
                        </span>
                        <span className="block text-[12px] text-neutral-first/50">
                            {row.progres_reference ?? ''}
                        </span>
                    </span>
                );
            },
        },
        {
            key: 'valid',
            header: label('rpcms_import_ok', 'OK'),
            getValue: (row) => (!row.valid ? 'no' : row.included ? 'yes' : 'left out'),
            render: (row) =>
                !row.valid ? (
                    <span className="font-medium text-toast-failed">
                        {label('rpcms_import_no', 'No')}
                    </span>
                ) : row.included ? (
                    <span className="text-toast-success">
                        {label('rpcms_import_yes', 'Yes')}
                    </span>
                ) : (
                    <span className="font-medium text-neutral-first/60">
                        {label('rpcms_import_left_out_one', 'Left out')}
                    </span>
                ),
        },
        {
            key: 'reason',
            header: label('rpcms_import_reason', 'What to fix'),
            sortable: false,
            // The platform's table cells do not wrap; this one must, or a long
            // message runs off the page (see HouseholdTable).
            render: (row) => (
                <span className="block min-w-72 max-w-120 whitespace-normal text-[13px] leading-snug text-neutral-first/75">
                    {[...row.errors.map((issue) => issue.message), row.note ?? '']
                        .filter(Boolean)
                        .join(' ') || '-'}
                </span>
            ),
        },
    ];

    return <DataTable items={rows} columns={columns} />;
}
