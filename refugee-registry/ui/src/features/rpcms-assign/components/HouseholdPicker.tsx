'use client';

import { formatWhen, useLabel } from '../labels';
import { plural } from '@/features/rpcms-import/labels';
import type { AssignHousehold } from '../types';

/**
 * Who serves a household: the partners linked to its programme who work in
 * its zone. Worked out by the API, never chosen here. None is a normal state
 * (amber, not red): the household waits for a partner in its zone.
 */
function ServedBy({ row }: { row: AssignHousehold }) {
    const label = useLabel();
    if (!row.address_complete) {
        return <span className="text-neutral-first/45">-</span>;
    }
    if (!row.served_under) {
        return (
            <span className="text-neutral-first/45">
                {label('rpcms_assign_choose_programme_first', 'choose a programme')}
            </span>
        );
    }
    if (row.serving_partners.length === 0) {
        return (
            <span className="text-amber-600">
                {label('rpcms_assign_no_partner_here', 'No partner serves this location yet')}
            </span>
        );
    }
    return (
        <>
            {/* RPCMS: one partner per zone, across all programmes (10 Dec 2026).
                Two here can only be partners recorded before the rule, so it
                is flagged as a clash to fix, not shown as a shared zone. */}
            {row.serving_partners.length > 1 ? (
                <span className="block text-[12px] text-toast-failed">
                    {label(
                        'rpcms_assign_zone_clash',
                        'Two partners in one zone - only one may work here. Move one in the registry.',
                    )}
                </span>
            ) : null}
            {row.serving_partners.map((p) => (
                <span key={p.partner_ref} className="block">
                    {p.name}
                    {p.blockers.length ? (
                        <span className="block text-[12px] text-toast-failed">
                            {label('rpcms_assign_blocked', 'may not operate')}:{' '}
                            {p.blockers.join('; ')}
                        </span>
                    ) : null}
                </span>
            ))}
        </>
    );
}

/**
 * The pool, with a checkbox per household.
 *
 * "Select all" selects EVERY HOUSEHOLD ON THIS PAGE and says so. A button that
 * silently meant "all two thousand the filter matches" would be the easiest
 * way to enrol nine hundred households in the wrong programme, and the count
 * beside it is what an officer checks before pressing Enrol or Withdraw.
 */
export default function HouseholdPicker({
    households,
    total,
    loading,
    selected,
    onToggle,
    onToggleAll,
    showServedBy = false,
    showProgramme = false,
    emptyMessage,
}: {
    households: AssignHousehold[];
    total: number;
    loading: boolean;
    selected: Set<string>;
    onToggle: (id: string) => void;
    onToggleAll: (on: boolean) => void;
    showServedBy?: boolean;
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
                                {label('rpcms_assign_household', 'Household')}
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
                            {showProgramme ? (
                                <th className={head}>
                                    {label('rpcms_assign_programmes', 'Programmes')}
                                </th>
                            ) : null}
                            {showServedBy ? (
                                <th className={head}>
                                    {label('rpcms_assign_served_by', 'Served by')}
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
                                        {row.household_ref ?? row.progres_id ?? '-'}
                                        {row.progres_id &&
                                        row.progres_id !== row.household_ref ? (
                                            <span className="block text-[12px] font-normal text-neutral-first/45">
                                                {label('rpcms_assign_head', 'Head')}{' '}
                                                {row.progres_id}
                                            </span>
                                        ) : null}
                                    </td>
                                    <td className={cell}>
                                        {row.location_name ?? row.location_code ?? '-'}
                                        {row.location_name && row.location_code ? (
                                            <span className="block text-[12px] text-neutral-first/45">
                                                {row.location_code}
                                            </span>
                                        ) : null}
                                        {!row.address_complete ? (
                                            <span className="block text-[12px] text-toast-failed">
                                                {label(
                                                    'rpcms_assign_address_incomplete',
                                                    'Address stops at {where}: record the zone before assigning',
                                                ).replace(
                                                    '{where}',
                                                    row.address_stops_at ?? '-',
                                                )}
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
                                        {row.number_of_elderly_members ? (
                                            <span className="block text-[12px] text-neutral-first/45">
                                                {row.number_of_elderly_members}{' '}
                                                {label('rpcms_assign_aged_60', 'aged 60+')}
                                            </span>
                                        ) : null}
                                    </td>
                                    <td className={`${cell} whitespace-nowrap`}>
                                        {formatWhen(row.registered_at)}
                                    </td>
                                    {showProgramme ? (
                                        <td className={cell}>
                                            {row.programmes.length ? (
                                                row.programmes.map((code) => (
                                                    <span key={code} className="block whitespace-nowrap">
                                                        {code}
                                                    </span>
                                                ))
                                            ) : (
                                                <span className="text-neutral-first/45">
                                                    {label('rpcms_assign_none', 'none yet')}
                                                </span>
                                            )}
                                            {row.clash ? (
                                                <span className="block max-w-80 text-[12px] text-toast-failed">
                                                    {label(
                                                        'rpcms_assign_clash',
                                                        'Cannot be enrolled here',
                                                    )}
                                                    : {row.clash}
                                                </span>
                                            ) : null}
                                        </td>
                                    ) : null}
                                    {showServedBy ? (
                                        <td className={cell}>
                                            <ServedBy row={row} />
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
                        'Showing the first {shown} of {total}. Narrow the filter, or act on these and the rest will move up.',
                    )
                        .replace('{shown}', String(households.length))
                        .replace('{total}', String(total))}
                </p>
            ) : null}
        </>
    );
}
