'use client';

import { formatWhen, useLabel } from '../labels';
import { plural } from '@/features/rpcms-import/labels';
import type { AssignHousehold } from '../types';

/**
 * The pool, with a checkbox per household.
 *
 * "Select all" selects EVERY HOUSEHOLD ON THIS PAGE and says so. A button that
 * silently meant "all two thousand the filter matches" would be the easiest
 * way to assign nine hundred households to the wrong partner, and the count
 * beside it is what an officer checks before pressing Assign.
 */
export default function HouseholdPicker({
    households,
    total,
    loading,
    selected,
    onToggle,
    onToggleAll,
    showPartner = false,
    showProgramme = false,
    emptyMessage,
}: {
    households: AssignHousehold[];
    total: number;
    loading: boolean;
    selected: Set<string>;
    onToggle: (id: string) => void;
    onToggleAll: (on: boolean) => void;
    showPartner?: boolean;
    showProgramme?: boolean;
    emptyMessage: string;
}) {
    const label = useLabel();
    const allOnPage =
        households.length > 0 &&
        households.every((row) => selected.has(row.internal_record_id));
    const cell = 'px-4 py-2.5 text-[14px] text-neutral-first';
    const head =
        'px-4 py-2.5 text-left text-[13px] font-medium text-neutral-first/60';

    if (loading) {
        return (
            <div className="px-4 py-10 text-center text-[14px] text-neutral-first/50">
                {label('loading', 'Loading')}
            </div>
        );
    }

    if (households.length === 0) {
        return (
            <div className="px-4 py-10 text-center text-[14px] text-neutral-first/50">
                {emptyMessage}
            </div>
        );
    }

    return (
        <>
            <div className="flex flex-wrap items-center justify-between gap-2 border-b border-secondary-second px-4 py-2">
                <label className="flex items-center gap-2 text-[13px] text-neutral-first">
                    <input
                        type="checkbox"
                        checked={allOnPage}
                        onChange={(event) => onToggleAll(event.target.checked)}
                    />
                    {label('rpcms_assign_select_page', 'Select the')}{' '}
                    {households.length}{' '}
                    {label('rpcms_assign_on_this_page', 'shown here')}
                </label>
                <span className="text-[13px] text-neutral-first/60">
                    {selected.size} {label('rpcms_assign_selected', 'selected')}
                    {total > households.length ? (
                        <>
                            {' · '}
                            {label('rpcms_assign_matching', 'the filter matches')}{' '}
                            {total}
                        </>
                    ) : null}
                </span>
            </div>

            <div className="overflow-x-auto">
                <table className="w-full border-collapse">
                    <thead>
                        <tr className="border-b border-secondary-second">
                            <th className={`${head} w-10`} />
                            <th className={head}>
                                {label('rpcms_assign_id', 'ID')}
                            </th>
                            <th className={head}>
                                {label('rpcms_assign_where', 'Location')}
                            </th>
                            <th className={head}>
                                {label('rpcms_assign_people', 'People')}
                            </th>
                            <th className={head}>
                                {label('rpcms_assign_registered', 'Registered')}
                            </th>
                            {showPartner ? (
                                <th className={head}>
                                    {label('rpcms_assign_partner', 'Partner')}
                                </th>
                            ) : null}
                            {showProgramme ? (
                                <th className={head}>
                                    {label('rpcms_assign_programme', 'Programme')}
                                </th>
                            ) : null}
                        </tr>
                    </thead>
                    <tbody>
                        {households.map((row) => {
                            const checked = selected.has(row.internal_record_id);
                            return (
                                <tr
                                    key={row.internal_record_id}
                                    onClick={() => onToggle(row.internal_record_id)}
                                    className={`cursor-pointer border-b border-secondary-second/60 ${
                                        checked ? 'bg-secondary-first' : ''
                                    }`}
                                >
                                    <td className={cell}>
                                        <input
                                            type="checkbox"
                                            checked={checked}
                                            onChange={() =>
                                                onToggle(row.internal_record_id)
                                            }
                                            onClick={(event) => event.stopPropagation()}
                                        />
                                    </td>
                                    <td className={`${cell} whitespace-nowrap font-medium`}>
                                        {row.progres_id ?? '-'}
                                    </td>
                                    <td className={cell}>
                                        {row.location_name ?? row.location_code ?? '-'}
                                        {row.location_name && row.location_code ? (
                                            <span className="block text-[12px] text-neutral-first/45">
                                                {row.location_code}
                                            </span>
                                        ) : null}
                                    </td>
                                    <td className={`${cell} whitespace-nowrap`}>
                                        {row.household_size ?? '-'}
                                        {row.number_of_children ? (
                                            <span className="block text-[12px] text-neutral-first/45">
                                                {plural(
                                                    row.number_of_children,
                                                    label('rpcms_assign_child', 'child'),
                                                    label('rpcms_assign_children', 'children'),
                                                )}
                                            </span>
                                        ) : null}
                                    </td>
                                    <td className={`${cell} whitespace-nowrap`}>
                                        {formatWhen(row.registered_at)}
                                    </td>
                                    {showPartner ? (
                                        <td className={cell}>
                                            {row.partner_ref ?? (
                                                <span className="text-neutral-first/45">
                                                    {label('rpcms_assign_none', 'none yet')}
                                                </span>
                                            )}
                                        </td>
                                    ) : null}
                                    {showProgramme ? (
                                        <td className={cell}>
                                            {row.programme_code ?? (
                                                <span className="text-neutral-first/45">
                                                    {label('rpcms_assign_none', 'none yet')}
                                                </span>
                                            )}
                                        </td>
                                    ) : null}
                                </tr>
                            );
                        })}
                    </tbody>
                </table>
            </div>

            {total > households.length ? (
                <p className="px-4 py-3 text-[13px] text-neutral-first/55">
                    {label(
                        'rpcms_assign_paged',
                        'Showing the first {shown} of {total}. Narrow the filter, or assign these and the rest will move up.',
                    )
                        .replace('{shown}', String(households.length))
                        .replace('{total}', String(total))}
                </p>
            ) : null}
        </>
    );
}
