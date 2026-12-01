'use client';

import { useCallback, useEffect, useMemo, useState } from 'react';
import { toast } from 'react-toastify';

import { BreadcrumbBar } from '@/components/shared';
import { Link } from '@/i18n/navigation';

import { AssignApiError, assignApi } from '@/features/rpcms-assign/api';
import FilterBar from '@/features/rpcms-assign/components/FilterBar';
import HouseholdPicker from '@/features/rpcms-assign/components/HouseholdPicker';
import Select from '@/features/rpcms-assign/components/Select';
import { PAGE_SIZE, useLabel } from '@/features/rpcms-assign/labels';
import { plural } from '@/features/rpcms-import/labels';
import type {
    AssignHousehold,
    AssignLocation,
    AssignmentOverview,
    AssignPartner,
    NotAssigned,
} from '@/features/rpcms-assign/types';

/**
 * Step 1 of assignment: which NGO serves which household.
 *
 * The pool is every registered household with no partner yet, whatever brought
 * it in - a CSV, or one typed into the staff form. Assigning takes households
 * OUT of the pool, so the list shrinks as the work is done and what is left is
 * always the work remaining.
 *
 * Nothing here is a payment and nothing here is approved. It records which
 * partner serves the household; the programme comes next, on its own screen.
 */
export default function AssignPartnerPage() {
    const label = useLabel();

    const [overview, setOverview] = useState<AssignmentOverview | null>(null);
    const [partners, setPartners] = useState<AssignPartner[]>([]);
    const [locations, setLocations] = useState<AssignLocation[]>([]);
    const [partnerRef, setPartnerRef] = useState('');

    const [locationCode, setLocationCode] = useState('');
    const [search, setSearch] = useState('');

    const [households, setHouseholds] = useState<AssignHousehold[]>([]);
    const [total, setTotal] = useState(0);
    const [loading, setLoading] = useState(true);
    const [selected, setSelected] = useState<Set<string>>(new Set());
    const [busy, setBusy] = useState(false);
    const [refused, setRefused] = useState<NotAssigned[]>([]);
    // Where the chosen partner works, and how many pool households lie outside
    // it. Reported, not silently dropped: "3 more are outside" tells an officer
    // the list is short on purpose.
    const [area, setArea] = useState<{ code: string; name: string; partner: string } | null>(null);
    const [outside, setOutside] = useState(0);

    const partner = useMemo(
        () => partners.find((p) => p.partner_ref === partnerRef),
        [partners, partnerRef],
    );
    const blocked = (partner?.blockers.length ?? 0) > 0;

    // A PARTNER ONLY TAKES HOUSEHOLDS INSIDE ITS OPERATING AREA (25 Nov 2026).
    // Once one is chosen, the location filter offers only its area and the
    // places inside it, and the list holds only households it may take. The
    // server checks the same rule on every household it is sent, so this is
    // the screen agreeing with it, not the only guard.
    const placesForPartner = useMemo(() => {
        if (!partner?.location_code) return locations;
        const children = new Map<string, string[]>();
        for (const place of locations) {
            if (!place.parent_code) continue;
            children.set(place.parent_code, [...(children.get(place.parent_code) ?? []), place.code]);
        }
        const inside = new Set<string>();
        const walk = (code: string) => {
            inside.add(code);
            for (const child of children.get(code) ?? []) walk(child);
        };
        walk(partner.location_code);
        return locations.filter((place) => inside.has(place.code));
    }, [locations, partner]);

    const fail = useCallback(
        (error: unknown, fallback: string) =>
            toast.error(
                error instanceof AssignApiError ? error.message : label('x', fallback),
            ),
        [label],
    );

    useEffect(() => {
        void (async () => {
            try {
                const [list, places, counts] = await Promise.all([
                    assignApi.partners(),
                    assignApi.locations(),
                    assignApi.overview(),
                ]);
                setPartners(list);
                setLocations(places);
                setOverview(counts);
            } catch (error) {
                fail(error, 'The partners could not be loaded.');
            }
        })();
    }, [fail]);

    const load = useCallback(async () => {
        setLoading(true);
        try {
            const page = await assignApi.households({
                unassigned: true,
                location_code: locationCode || undefined,
                search: search.trim() || undefined,
                serving_partner: partnerRef || undefined,
                limit: PAGE_SIZE,
            });
            setHouseholds(page.households);
            setTotal(page.total);
            setArea(page.partner_area);
            setOutside(page.outside_partner_area);
            // Anything no longer in the pool cannot stay selected.
            const live = new Set(page.households.map((h) => h.internal_record_id));
            setSelected((was) => new Set([...was].filter((id) => live.has(id))));
        } catch (error) {
            setHouseholds([]);
            setTotal(0);
            setArea(null);
            setOutside(0);
            fail(error, 'The households could not be loaded.');
        } finally {
            setLoading(false);
        }
    }, [locationCode, search, partnerRef, fail]);

    useEffect(() => {
        const timer = setTimeout(() => void load(), 250);
        return () => clearTimeout(timer);
    }, [load]);

    const toggle = (id: string) =>
        setSelected((was) => {
            const next = new Set(was);
            if (next.has(id)) next.delete(id);
            else next.add(id);
            return next;
        });

    const toggleAll = (on: boolean) =>
        setSelected((was) => {
            const next = new Set(was);
            for (const row of households) {
                if (on) next.add(row.internal_record_id);
                else next.delete(row.internal_record_id);
            }
            return next;
        });

    const assign = async () => {
        const chosen = households.filter((h) => selected.has(h.internal_record_id));
        if (!partnerRef || chosen.length === 0) return;
        setBusy(true);
        setRefused([]);
        try {
            const result = await assignApi.assignPartner(partnerRef, chosen);
            setOverview(result.overview);
            setRefused(result.not_assigned);
            setSelected(new Set());
            toast.success(
                label(
                    'rpcms_assign_partner_done',
                    '{n} household(s) assigned to {partner}.',
                )
                    .replace('{n}', String(result.assigned))
                    .replace('{partner}', partner?.name ?? partnerRef),
            );
            setPartners(await assignApi.partners());
            await load();
        } catch (error) {
            fail(error, 'Nothing was assigned.');
        } finally {
            setBusy(false);
        }
    };

    return (
        <div className="min-h-screen bg-secondary-first">
            <div className="flex min-h-17.5 w-full items-center py-2">
                <div className="flex w-full flex-wrap items-start gap-x-3 gap-y-2 px-3 sm:justify-between sm:px-6 lg:px-7.5">
                    {/* The breadcrumb takes the free width, so the link sits on
                        the same line at the right, as on every other page -
                        rather than wrapping under the title. */}
                    <div className="flex min-w-0 items-start sm:flex-1">
                        <BreadcrumbBar
                            breadcrumb={[
                                { label: label('rpcms_assign_title', 'Assign households') },
                                { label: label('rpcms_assign_to_partner', 'To a partner') },
                            ]}
                        />
                    </div>
                    <Link
                        href="/rpcms-assign/programme"
                        className="flex h-10 items-center rounded-[8px] border border-secondary-second bg-neutral-second px-4 text-[14px] font-medium text-neutral-first"
                    >
                        {label('rpcms_assign_next_programme', 'Next: assign a programme')} →
                    </Link>
                </div>
            </div>

            <div className="mx-3 mb-15 space-y-3 sm:mx-6 lg:mx-7.5">
                <div className="rounded-[10px] bg-neutral-second px-4 py-4">
                    <p className="max-w-240 text-[13px] leading-snug text-neutral-first/60">
                        {label(
                            'rpcms_assign_partner_intro',
                            'Every registered household that has no partner yet. Choose the partner, narrow the list to where it works, and assign. Assigned households leave this list, so what is left is always what is still to do. The programme is chosen afterwards, on the next screen.',
                        )}
                    </p>
                    {overview ? (
                        <p className="mt-2 text-[13px] text-neutral-first/70">
                            {overview.without_partner}{' '}
                            {label(
                                'rpcms_assign_without_partner',
                                'of {total} registered households have no partner',
                            ).replace('{total}', String(overview.total))}
                            {' · '}
                            {overview.without_programme}{' '}
                            {label(
                                'rpcms_assign_without_programme',
                                'have a partner but no programme',
                            )}
                        </p>
                    ) : null}
                </div>

                <div className="space-y-3 rounded-[10px] bg-neutral-second px-4 py-4">
                    <label className="flex flex-col gap-1">
                        <span className="text-[13px] text-neutral-first/60">
                            {label('rpcms_assign_choose_partner', 'Partner')}
                        </span>
                        <Select
                            value={partnerRef}
                            onChange={(event) => {
                                const ref = event.target.value;
                                setPartnerRef(ref);
                                // The list is already limited to where that
                                // partner works; the filter starts at "anywhere
                                // in its area" and narrows inside it.
                                setLocationCode('');
                            }}
                            className="w-full max-w-150"
                        >
                            <option value="">
                                {label('rpcms_assign_pick', 'Choose a partner…')}
                            </option>
                            {partners.map((p) => (
                                <option key={p.partner_ref} value={p.partner_ref}>
                                    {p.name} · {p.partner_ref}
                                    {p.blockers.length
                                        ? ` — ${p.blockers.join('; ')}`
                                        : ` — ${plural(p.households, 'household', 'households')}`}
                                </option>
                            ))}
                        </Select>
                    </label>

                    {partner ? (
                        <p
                            className={`text-[13px] ${
                                blocked ? 'text-toast-failed' : 'text-neutral-first/70'
                            }`}
                        >
                            {blocked
                                ? `${partner.name} ${label('rpcms_assign_blocked', 'may not operate')}: ${partner.blockers.join('; ')}.`
                                : `${partner.name} · ${partner.location_name ?? label('rpcms_assign_nowhere', 'no location recorded')} · ${partner.households} ${label('rpcms_assign_already', 'households already')}`}
                        </p>
                    ) : null}

                    {area ? (
                        <p className="text-[13px] text-neutral-first/70">
                            {label(
                                'rpcms_assign_inside_area',
                                'Only households inside {partner}\'s operating area ({area}) are listed - a partner cannot be given one outside it.',
                            )
                                .replace('{partner}', area.partner)
                                .replace('{area}', area.name)}
                            {outside > 0
                                ? ` ${label(
                                      'rpcms_assign_outside_area',
                                      '{n} more waiting households are recorded outside it, or too coarsely to know.',
                                  ).replace('{n}', String(outside))}`
                                : ''}
                        </p>
                    ) : null}

                    <FilterBar
                        locations={placesForPartner}
                        anywhereLabel={
                            area
                                ? label('rpcms_assign_anywhere_in', 'Anywhere in {area}').replace(
                                      '{area}',
                                      area.name,
                                  )
                                : undefined
                        }
                        locationHelp={area ? null : undefined}
                        locationCode={locationCode}
                        onLocation={setLocationCode}
                        search={search}
                        onSearch={setSearch}
                        minAge=""
                        maxAge=""
                        onAges={() => undefined}
                    />
                </div>

                {refused.length ? (
                    <div className="rounded-[10px] bg-neutral-second px-4 py-4">
                        <p className="text-[14px] font-medium text-neutral-first">
                            {label(
                                'rpcms_assign_not_assigned',
                                'Not assigned, and why',
                            )}
                        </p>
                        <ul className="mt-1 space-y-1">
                            {refused.map((row) => (
                                <li
                                    key={row.internal_record_id}
                                    className="text-[13px] text-toast-failed"
                                >
                                    {row.progres_id ?? row.internal_record_id}: {row.reason}
                                </li>
                            ))}
                        </ul>
                    </div>
                ) : null}

                <div className="overflow-hidden rounded-[10px] bg-neutral-second">
                    <HouseholdPicker
                        households={households}
                        total={total}
                        loading={loading}
                        selected={selected}
                        onToggle={toggle}
                        onToggleAll={toggleAll}
                        emptyMessage={
                            area
                                ? label(
                                      'rpcms_assign_pool_empty_area',
                                      'No household waiting for a partner is inside {partner}\'s operating area. Register or import households there, or choose another partner.',
                                  ).replace('{partner}', area.partner)
                                : label(
                                      'rpcms_assign_pool_empty',
                                      'No household is waiting for a partner here. Try a wider location, or import or register some first.',
                                  )
                        }
                    />
                </div>

                {/* The action stays in view. With a long pool the button sat
                    below the last row, so after ticking households at the top
                    an officer had to scroll to the bottom to act on them. */}
                <div className="sticky bottom-0 z-10 -mx-3 flex flex-wrap items-center gap-3 border-t border-secondary-second bg-secondary-first/95 px-3 py-3 backdrop-blur sm:-mx-6 sm:px-6 lg:-mx-7.5 lg:px-7.5">
                    <button
                        type="button"
                        disabled={busy || blocked || !partnerRef || selected.size === 0}
                        onClick={() => void assign()}
                        className="flex h-10 items-center rounded-[8px] bg-primary-second px-4 text-[14px] font-medium text-neutral-second disabled:opacity-40"
                    >
                        {busy
                            ? label('rpcms_assign_working', 'Assigning…')
                            : label('rpcms_assign_do', 'Assign {n} to {partner}')
                                  .replace('{n}', String(selected.size))
                                  .replace(
                                      '{partner}',
                                      partner?.name ??
                                          label('rpcms_assign_a_partner', 'a partner'),
                                  )}
                    </button>
                    <span className="text-[13px] text-neutral-first/55">
                        {label(
                            'rpcms_assign_no_payment',
                            'This records who serves the household. It approves no payment.',
                        )}
                    </span>
                </div>
            </div>
        </div>
    );
}
