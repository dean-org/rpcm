'use client';

import { DataTable } from '@/components/shared';
import type { ColumnDef } from '@/components/shared/entity-list/types';

import { APPROVAL_STATE, HOUSEHOLD_STATE, PROGRES_ANSWER, formatWhen, useLabel } from '../labels';
import type { ImportHousehold } from '../types';

/**
 * THE TABLE: one row per household, in file order, with what ProGres v4 said
 * about it.
 *
 * Only an answer, a reference and a time are shown, because only those three
 * are stored. No refugee profile data comes back from ProGres and none is kept.
 *
 * LAYOUT. The platform's DataTable sets every cell to `whitespace-nowrap`, so a
 * long reason pushed the table past the edge of the page and the one column an
 * officer most needs was cut off. The reason therefore opts back into wrapping
 * with a fixed minimum width, and the table has seven columns instead of nine:
 * the ProGres reference and time sit under the answer, and "Registered as"
 * appears only once a household has been registered.
 */
export default function HouseholdTable({ rows }: { rows: ImportHousehold[] }) {
    const label = useLabel();

    const reason = (row: ImportHousehold): string => {
        if (row.submit_error) return row.submit_error;
        if (row.errors.length === 0) return '';
        const first = row.errors[0];
        const more = row.errors.length - 1;
        return more > 0
            ? `${first.message} (+${more} ${label('rpcms_import_more', 'more')})`
            : first.message;
    };

    const anyRegistered = rows.some((row) => row.household_reference);

    const columns: ColumnDef<ImportHousehold>[] = [
        {
            key: 'line',
            header: label('rpcms_import_line', 'Line'),
            getValue: (row) => row.line,
        },
        {
            // The household column as the file wrote it - a label such as
            // HH-1 - with the head's own ProGres ID underneath.
            key: 'progres_id',
            header: label('rpcms_import_household', 'Household'),
            getValue: (row) => row.progres_id ?? '-',
            render: (row) => (
                <span className="block">
                    <span className="font-medium">{row.progres_id ?? '-'}</span>
                    {row.head_progres_id && row.head_progres_id !== row.progres_id ? (
                        <span className="block text-[12px] text-neutral-first/50">
                            {label('rpcms_import_head', 'Head')}: {row.head_progres_id}
                        </span>
                    ) : null}
                </span>
            ),
        },
        {
            // Registered / listed. A person with no ProGres ID, or one ProGres
            // refused, is left out; the lines below say who and why.
            key: 'members',
            header: label('rpcms_import_members', 'People'),
            getValue: (row) => row.members,
            render: (row) => {
                const included = row.members_included ?? row.members;
                return included === row.members ? (
                    <span>{row.members}</span>
                ) : (
                    <span className="block">
                        {included} {label('rpcms_import_of', 'of')} {row.members}
                        <span className="block text-[12px] text-neutral-first/50">
                            {row.members - included}{' '}
                            {label('rpcms_import_left_out', 'left out')}
                        </span>
                    </span>
                );
            },
        },
        {
            key: 'location_code',
            header: label('rpcms_import_location', 'Location'),
            getValue: (row) => row.location_name ?? row.location_code ?? '-',
            render: (row) => (
                <span className="block">
                    {row.location_name ?? row.location_code ?? '-'}
                    {row.location_name && row.location_code ? (
                        <span className="block text-[12px] text-neutral-first/45">
                            {row.location_code}
                        </span>
                    ) : null}
                </span>
            ),
        },
        {
            key: 'state',
            header: label('rpcms_import_state', 'Status'),
            getValue: (row) => row.approval_status ?? row.state,
            // Once a household is submitted, its state stops being the useful
            // thing - every one of them says SUBMITTED. What matters then is
            // whether it has been APPROVED, because only an approved household
            // is in the register and visible to the assignment screens.
            render: (row) => {
                const approval = row.approval_status
                    ? APPROVAL_STATE[row.approval_status]
                    : null;
                const state = HOUSEHOLD_STATE[row.state];
                return approval ? (
                    <span className={`font-medium ${approval.tone}`}>
                        {label(approval.key, approval.label)}
                    </span>
                ) : (
                    <span className={`font-medium ${state.tone}`}>
                        {label(state.key, state.label)}
                    </span>
                );
            },
        },
        {
            key: 'progres_outcome',
            header: label('rpcms_import_progres_answer_head', "ProGres (head)"),
            getValue: (row) => row.progres_outcome ?? '-',
            render: (row) => {
                const answer = row.progres_outcome ? PROGRES_ANSWER[row.progres_outcome] : null;
                if (!row.progres_outcome) return <span className="text-neutral-first/40">-</span>;
                return (
                    <span className="block">
                        <span className={`font-medium ${answer?.tone ?? ''}`}>
                            {answer ? label(answer.key, answer.label) : row.progres_outcome}
                        </span>
                        <span className="block text-[12px] text-neutral-first/50">
                            {row.progres_reference ?? ''}
                        </span>
                        <span className="block text-[12px] text-neutral-first/40">
                            {formatWhen(row.progres_at)}
                        </span>
                    </span>
                );
            },
        },
        ...(anyRegistered
            ? [
                {
                    key: 'household_reference',
                    header: label('rpcms_import_registered_as', 'Registered as'),
                    getValue: (row: ImportHousehold) => row.household_reference ?? '-',
                },
            ]
            : []),
        {
            key: 'reason',
            header: label('rpcms_import_reason', 'What to fix'),
            sortable: false,
            render: (row) => (
                <span className="block min-w-72 max-w-120 whitespace-normal text-[13px] leading-snug text-neutral-first/75">
                    {reason(row) || <span className="text-neutral-first/30">-</span>}
                </span>
            ),
        },
    ];

    return <DataTable items={rows} columns={columns} />;
}
