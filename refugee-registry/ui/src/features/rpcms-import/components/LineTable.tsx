'use client';

import { DataTable } from '@/components/shared';
import type { ColumnDef } from '@/components/shared/entity-list/types';

import { useLabel } from '../labels';
import type { ImportLine } from '../types';

/** One row per line of the uploaded file: the people, and which cell was wrong. */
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
            header: label('rpcms_import_id', 'ID'),
            getValue: (row) => row.progres_id ?? '-',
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
            key: 'valid',
            header: label('rpcms_import_ok', 'OK'),
            getValue: (row) => (row.valid ? 'yes' : 'no'),
            render: (row) =>
                row.valid ? (
                    <span className="text-toast-success">
                        {label('rpcms_import_yes', 'Yes')}
                    </span>
                ) : (
                    <span className="font-medium text-toast-failed">
                        {label('rpcms_import_no', 'No')}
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
                    {row.errors.map((issue) => issue.message).join(' ') || '-'}
                </span>
            ),
        },
    ];

    return <DataTable items={rows} columns={columns} />;
}
