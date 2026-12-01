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
    AssignProgramme,
    NotAssigned,
} from '@/features/rpcms-assign/types';

/**
 * Step 2 of assignment: which programme a partner's households are registered
 * under.
 *
 * The partner comes first and the programme list follows FROM it: PBMS decides
 * which programmes a partner is linked to, so a programme this screen does not
 * offer is one the server would refuse anyway. A partner may serve several
 * programmes and a programme may be served by several partners - that is the
 * normal case, which is why the two are chosen in this order.
 *
 * The target area is PBMS's, and a household outside it is refused ONE AT A
 * TIME: the rest of the selection still goes through, and every refusal names
 * the household and the area it was outside.
 */
export default function AssignProgrammePage() {
    const label = useLabel();

    const [overview, setOverview] = useState<AssignmentOverview | null>(null);
    const [partners, setPartners] = useState<AssignPartner[]>([]);
    const [locations, setLocations] = useState<AssignLocation[]>([]);
    const [programmes, setProgrammes] = useState<AssignProgramme[]>([]);

    const [partnerRef, setPartnerRef] = useState('');
    const [programmeCode, setProgrammeCode] = useState('');

    const [locationCode, setLocationCode] = useState('');
    const [search, setSearch] = useState('');
    const [minAge, setMinAge] = useState('');
    const [maxAge, setMaxAge] = useState('');
    const [includeAssigned, setIncludeAssigned] = useState(false);

    const [households, setHouseholds] = useState<AssignHousehold[]>([]);
    const [total, setTotal] = useState(0);
    const [loading, setLoading] = useState(false);
    const [selected, setSelected] = useState<Set<string>>(new Set());
    const [busy, setBusy] = useState(false);
    const [refused, setRefused] = useState<NotAssigned[]>([]);
    // Households this partner holds but that lie outside its operating area -
    // possible only for one assigned before 25 Nov 2026, when that was not yet
    // checked. They cannot be registered under a programme by this partner, so
    // they are counted and named here rather than listed and then refused.
    const [outside, setOutside] = useState(0);
    const [area, setArea] = useState<{ code: string; name: string; partner: string } | null>(null);

    const partner = useMemo(
        () => partners.find((p) => p.partner_ref === partnerRef),
        [partners, partnerRef],
    );
    const programme = useMemo(
        () => programmes.find((p) => p.code === programmeCode),
        [programmes, programmeCode],
    );
    const blocked = (partner?.blockers.length ?? 0) > 0;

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
                // Only partners that actually have households to register.
                setPartners(list.filter((p) => p.households > 0));
                setLocations(places);
                setOverview(counts);
            } catch (error) {
                fail(error, 'The partners could not be loaded.');
            }
        })();
    }, [fail]);

    // The programmes follow from the partner, so they are reloaded with it.
    useEffect(() => {
        setProgrammeCode('');
        setProgrammes([]);
        if (!partnerRef) return;
        void (async () => {
            try {
                setProgrammes(await assignApi.programmes(partnerRef));
            } catch (error) {
                fail(error, 'The programmes could not be loaded.');
            }
        })();
    }, [partnerRef, fail]);

    const load = useCallback(async () => {
        if (!partnerRef) {
            setHouseholds([]);
            setTotal(0);
            return;
        }
        setLoading(true);
        try {
            const page = await assignApi.households({
                partner_ref: partnerRef,
                programme: includeAssigned ? 'any' : 'none',
                location_code: locationCode || undefined,
                search: search.trim() || undefined,
                min_age: minAge.trim() ? Number(minAge) : undefined,
                max_age: maxAge.trim() ? Number(maxAge) : undefined,
                serving_partner: partnerRef,
                limit: PAGE_SIZE,
            });
            setHouseholds(page.households);
            setTotal(page.total);
            setOutside(page.outside_partner_area);
            setArea(page.partner_area);
            const live = new Set(page.households.map((h) => h.internal_record_id));
            setSelected((was) => new Set([...was].filter((id) => live.has(id))));
        } catch (error) {
            setHouseholds([]);
            setTotal(0);
            setOutside(0);
            setArea(null);
            fail(error, 'The households could not be loaded.');
        } finally {
            setLoading(false);
        }
    }, [partnerRef, includeAssigned, locationCode, search, minAge, maxAge, fail]);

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
        if (!partnerRef || !programmeCode || chosen.length === 0) return;
        setBusy(true);
        setRefused([]);
        try {
            const result = await assignApi.assignProgramme(
                partnerRef,
                programmeCode,
                chosen,
            );
            setOverview(result.overview);
            setRefused(result.not_assigned);
            setSelected(new Set());
            toast.success(
                label(
                    'rpcms_assign_programme_done',
                    '{n} household(s) registered under {programme}.',
                )
                    .replace('{n}', String(result.assigned))
                    .replace('{programme}', programmeCode),
            );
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
                    <div className="flex min-w-0 items-start sm:flex-1">
                        <BreadcrumbBar
                            breadcrumb={[
                                { label: label('rpcms_assign_title', 'Assign households') },
                                {
                                    label: label(
                                        'rpcms_assign_to_programme',
                                        'To a programme',
                                    ),
                                },
                            ]}
                        />
                    </div>
                    <Link
                        href="/rpcms-assign/partner"
                        className="flex h-10 items-center rounded-[8px] border border-secondary-second bg-neutral-second px-4 text-[14px] font-medium text-neutral-first"
                    >
                        ← {label('rpcms_assign_back_partner', 'Back to partners')}
                    </Link>
                </div>
            </div>

            <div className="mx-3 mb-15 space-y-3 sm:mx-6 lg:mx-7.5">
                <div className="rounded-[10px] bg-neutral-second px-4 py-4">
                    <p className="max-w-240 text-[13px] leading-snug text-neutral-first/60">
                        {label(
                            'rpcms_assign_programme_intro',
                            "Choose a partner, then one of the programmes PBMS has linked it to, then the households to register under it. Only households already assigned to that partner are listed. A household outside the programme's target area is refused on its own and named — the rest still go through.",
                        )}
                    </p>
                    {overview ? (
                        <p className="mt-2 text-[13px] text-neutral-first/70">
                            {overview.without_programme}{' '}
                            {label(
                                'rpcms_assign_waiting_programme',
                                'households have a partner and are waiting for a programme',
                            )}
                        </p>
                    ) : null}
                </div>

                <div className="space-y-3 rounded-[10px] bg-neutral-second px-4 py-4">
                    <div className="flex flex-wrap gap-3">
                        <label className="flex flex-col gap-1">
                            <span className="text-[13px] text-neutral-first/60">
                                {label('rpcms_assign_choose_partner', 'Partner')}
                            </span>
                            <Select
                                value={partnerRef}
                                onChange={(event) => setPartnerRef(event.target.value)}
                                className="min-w-90"
                            >
                                <option value="">
                                    {label('rpcms_assign_pick', 'Choose a partner…')}
                                </option>
                                {partners.map((p) => (
                                    <option key={p.partner_ref} value={p.partner_ref}>
                                        {p.name} — {plural(p.households, 'household', 'households')}
                                    </option>
                                ))}
                            </Select>
                        </label>

                        <label className="flex flex-col gap-1">
                            <span className="text-[13px] text-neutral-first/60">
                                {label('rpcms_assign_choose_programme', 'Programme')}
                            </span>
                            <Select
                                value={programmeCode}
                                disabled={!partnerRef}
                                onChange={(event) =>
                                    setProgrammeCode(event.target.value)
                                }
                                className="min-w-90"
                            >
                                <option value="">
                                    {partnerRef && programmes.length === 0
                                        ? label(
                                              'rpcms_assign_no_programme',
                                              'PBMS has linked this partner to no active programme',
                                          )
                                        : label(
                                              'rpcms_assign_pick_programme',
                                              'Choose a programme…',
                                          )}
                                </option>
                                {programmes.map((p) => (
                                    <option key={p.code} value={p.code}>
                                        {p.code} · {p.name}
                                    </option>
                                ))}
                            </Select>
                        </label>
                    </div>

                    {blocked && partner ? (
                        <p className="text-[13px] text-toast-failed">
                            {partner.name}{' '}
                            {label('rpcms_assign_blocked', 'may not operate')}:{' '}
                            {partner.blockers.join('; ')}.
                        </p>
                    ) : null}

                    {area && outside > 0 ? (
                        <p className="text-[13px] text-amber-600">
                            {label(
                                'rpcms_assign_legacy_outside',
                                '{n} household(s) assigned to {partner} are recorded outside its operating area ({area}), so they are not listed and cannot be registered under a programme by it.',
                            )
                                .replace('{n}', String(outside))
                                .replace('{partner}', area.partner)
                                .replace('{area}', area.name)}
                        </p>
                    ) : null}

                    {programme ? (
                        <p className="text-[13px] text-neutral-first/70">
                            {label('rpcms_assign_target_area', 'Target area')}:{' '}
                            {programme.target_areas.length
                                ? programme.target_areas.join(', ')
                                : label(
                                      'rpcms_assign_no_target_area',
                                      'none set in PBMS — no household can be registered under it yet',
                                  )}
                        </p>
                    ) : null}

                    <FilterBar
                        locations={locations}
                        locationCode={locationCode}
                        onLocation={setLocationCode}
                        search={search}
                        onSearch={setSearch}
                        minAge={minAge}
                        maxAge={maxAge}
                        onAges={(min, max) => {
                            setMinAge(min);
                            setMaxAge(max);
                        }}
                        showAges
                    />

                    <label className="flex items-center gap-2 text-[13px] text-neutral-first/70">
                        <input
                            type="checkbox"
                            checked={includeAssigned}
                            onChange={(event) =>
                                setIncludeAssigned(event.target.checked)
                            }
                        />
                        {label(
                            'rpcms_assign_include_assigned',
                            'Also show households already under a programme (to move them)',
                        )}
                    </label>
                </div>

                {refused.length ? (
                    <div className="rounded-[10px] bg-neutral-second px-4 py-4">
                        <p className="text-[14px] font-medium text-neutral-first">
                            {label('rpcms_assign_not_assigned', 'Not assigned, and why')}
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
                        showProgramme
                        emptyMessage={
                            partnerRef
                                ? label(
                                      'rpcms_assign_none_for_partner',
                                      'This partner has no household waiting for a programme here. Try a wider location, or assign it more households first.',
                                  )
                                : label(
                                      'rpcms_assign_choose_first',
                                      'Choose a partner to see its households.',
                                  )
                        }
                    />
                </div>

                {/* Stays in view while scrolling a long list (see the partner screen). */}
                <div className="sticky bottom-0 z-10 -mx-3 flex flex-wrap items-center gap-3 border-t border-secondary-second bg-secondary-first/95 px-3 py-3 backdrop-blur sm:-mx-6 sm:px-6 lg:-mx-7.5 lg:px-7.5">
                    <button
                        type="button"
                        disabled={
                            busy ||
                            blocked ||
                            !programmeCode ||
                            selected.size === 0 ||
                            programme?.target_areas.length === 0
                        }
                        onClick={() => void assign()}
                        className="flex h-10 items-center rounded-[8px] bg-primary-second px-4 text-[14px] font-medium text-neutral-second disabled:opacity-40"
                    >
                        {busy
                            ? label('rpcms_assign_working', 'Assigning…')
                            : label(
                                  'rpcms_assign_do_programme',
                                  'Register {n} under {programme}',
                              )
                                  .replace('{n}', String(selected.size))
                                  .replace(
                                      '{programme}',
                                      programmeCode ||
                                          label(
                                              'rpcms_assign_a_programme',
                                              'a programme',
                                          ),
                                  )}
                    </button>
                    <span className="text-[13px] text-neutral-first/55">
                        {label(
                            'rpcms_assign_no_payment_programme',
                            'PBMS decides eligibility and entitlements from here. RPCMS still approves no payment.',
                        )}
                    </span>
                </div>
            </div>
        </div>
    );
}
