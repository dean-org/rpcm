'use client';

import { useCallback, useEffect, useMemo, useState } from 'react';
import { toast } from 'react-toastify';

import { BreadcrumbBar } from '@/components/shared';

import { AssignApiError, assignApi } from '@/features/rpcms-assign/api';
import FilterBar from '@/features/rpcms-assign/components/FilterBar';
import HouseholdPicker from '@/features/rpcms-assign/components/HouseholdPicker';
import Select from '@/features/rpcms-assign/components/Select';
import { PAGE_SIZE, useLabel } from '@/features/rpcms-assign/labels';
import type {
    AssignHousehold,
    AssignLocation,
    AssignmentOverview,
    AssignPartner,
    AssignProgramme,
    NotAssigned,
} from '@/features/rpcms-assign/types';

type Mode = 'enrol' | 'enrolled';

/**
 * Enrol households in programmes; withdraw them. The partners follow from
 * where they are.
 *
 * SEVERAL PROGRAMMES (8 Dec 2026). A household may be in any number of
 * programmes - cash for food, school support, an elderly pension - but never
 * two of the same benefit type whose dates overlap. The "Programmes" column
 * shows what each household is in already, and a red line says, before
 * anything is pressed, when enrolling it would give the same benefit twice.
 *
 * Two modes over one programme:
 *   Enrol     households inside its target area and not in it yet.
 *   Enrolled  households in it, to withdraw - with a reason, which is kept.
 *
 * Nobody chooses a partner: a household is served by every partner PBMS has
 * linked to the programme who works in its ZONE. A household no partner
 * serves yet is enrolled all the same and waits for one.
 */
export default function AssignProgrammePage() {
    const label = useLabel();

    const [overview, setOverview] = useState<AssignmentOverview | null>(null);
    const [locations, setLocations] = useState<AssignLocation[]>([]);
    const [programmes, setProgrammes] = useState<AssignProgramme[]>([]);
    const [partners, setPartners] = useState<AssignPartner[]>([]);

    const [programmeCode, setProgrammeCode] = useState('');
    const [mode, setMode] = useState<Mode>('enrol');

    const [locationCode, setLocationCode] = useState('');
    const [search, setSearch] = useState('');
    const [minAge, setMinAge] = useState('');
    const [maxAge, setMaxAge] = useState('');
    const [onlyUnenrolled, setOnlyUnenrolled] = useState(false);

    const [households, setHouseholds] = useState<AssignHousehold[]>([]);
    const [total, setTotal] = useState(0);
    const [outside, setOutside] = useState(0);
    const [already, setAlready] = useState(0);
    const [servingError, setServingError] = useState<string | null>(null);
    const [loading, setLoading] = useState(false);
    const [selected, setSelected] = useState<Set<string>>(new Set());
    const [busy, setBusy] = useState(false);
    const [refused, setRefused] = useState<NotAssigned[]>([]);
    const [waiting, setWaiting] = useState(0);
    const [reason, setReason] = useState('');

    const programme = useMemo(
        () => programmes.find((p) => p.code === programmeCode),
        [programmes, programmeCode],
    );
    const partnerNames = useMemo(
        () => new Map(partners.map((p) => [p.partner_ref, p])),
        [partners],
    );
    const withdrawing = mode === 'enrolled';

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
                const [list, places, counts, people] = await Promise.all([
                    assignApi.programmes(),
                    assignApi.locations(),
                    assignApi.overview(),
                    assignApi.partners(),
                ]);
                setProgrammes(list);
                setLocations(places);
                setOverview(counts);
                setPartners(people);
            } catch (error) {
                fail(error, 'The programmes could not be loaded.');
            }
        })();
    }, [fail]);

    const load = useCallback(async () => {
        // The enrolled list is a programme's own: nothing to show without one.
        if (withdrawing && !programmeCode) {
            setHouseholds([]);
            setTotal(0);
            return;
        }
        setLoading(true);
        try {
            const page = await assignApi.households({
                programme: withdrawing
                    ? programmeCode
                    : onlyUnenrolled
                      ? 'none'
                      : 'any',
                for_programme: withdrawing ? undefined : programmeCode || undefined,
                location_code: locationCode || undefined,
                search: search.trim() || undefined,
                min_age: minAge.trim() ? Number(minAge) : undefined,
                max_age: maxAge.trim() ? Number(maxAge) : undefined,
                limit: PAGE_SIZE,
            });
            setHouseholds(page.households);
            setTotal(page.total);
            setOutside(page.outside_target_area);
            setAlready(page.already_enrolled);
            setServingError(page.serving_error);
            const live = new Set(page.households.map((h) => h.internal_record_id));
            setSelected((was) => new Set([...was].filter((id) => live.has(id))));
        } catch (error) {
            setHouseholds([]);
            setTotal(0);
            setOutside(0);
            setAlready(0);
            setServingError(null);
            fail(error, 'The households could not be loaded.');
        } finally {
            setLoading(false);
        }
    }, [
        withdrawing,
        programmeCode,
        onlyUnenrolled,
        locationCode,
        search,
        minAge,
        maxAge,
        fail,
    ]);

    useEffect(() => {
        const timer = setTimeout(() => void load(), 250);
        return () => clearTimeout(timer);
    }, [load]);

    const switchMode = (next: Mode) => {
        setMode(next);
        setSelected(new Set());
        setRefused([]);
        setWaiting(0);
    };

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

    const chosen = () => households.filter((h) => selected.has(h.internal_record_id));

    const enrol = async () => {
        const rows = chosen();
        if (!programmeCode || rows.length === 0) return;
        setBusy(true);
        setRefused([]);
        try {
            const result = await assignApi.assignProgramme(programmeCode, rows);
            setOverview(result.overview);
            setRefused(result.not_assigned);
            setWaiting(result.without_partner);
            setSelected(new Set());
            toast.success(
                label('rpcms_assign_programme_done', '{n} household(s) enrolled in {programme}.')
                    .replace('{n}', String(result.assigned))
                    .replace('{programme}', programmeCode),
            );
            await load();
        } catch (error) {
            fail(error, 'Nothing was enrolled.');
        } finally {
            setBusy(false);
        }
    };

    const withdraw = async () => {
        const rows = chosen();
        if (!programmeCode || rows.length === 0 || reason.trim().length < 3) return;
        setBusy(true);
        setRefused([]);
        try {
            const result = await assignApi.withdrawProgramme(
                programmeCode,
                rows,
                reason.trim(),
            );
            setOverview(result.overview);
            setRefused(result.not_withdrawn);
            setWaiting(0);
            setSelected(new Set());
            setReason('');
            toast.success(
                label('rpcms_assign_withdraw_done', '{n} household(s) withdrawn from {programme}.')
                    .replace('{n}', String(result.withdrawn))
                    .replace('{programme}', programmeCode),
            );
            await load();
        } catch (error) {
            fail(error, 'Nothing was withdrawn.');
        } finally {
            setBusy(false);
        }
    };

    const linked = programme?.partners ?? [];
    const tab = (value: Mode, text: string) => (
        <button
            type="button"
            onClick={() => switchMode(value)}
            className={`h-9 rounded-[8px] px-4 text-[14px] ${
                mode === value
                    ? 'bg-primary-second font-medium text-neutral-second'
                    : 'border border-secondary-second text-neutral-first'
            }`}
        >
            {text}
        </button>
    );

    return (
        <div className="min-h-screen bg-secondary-first">
            <div className="flex min-h-17.5 w-full items-center py-2">
                <div className="flex w-full flex-wrap items-start gap-x-3 gap-y-2 px-3 sm:justify-between sm:px-6 lg:px-7.5">
                    <div className="flex min-w-0 items-start sm:flex-1">
                        <BreadcrumbBar
                            breadcrumb={[
                                { label: label('rpcms_assign_title', 'Assign households') },
                                { label: label('rpcms_assign_to_programme', 'Programmes') },
                            ]}
                        />
                    </div>
                </div>
            </div>

            <div className="mx-3 mb-15 space-y-3 sm:mx-6 lg:mx-7.5">
                <div className="rounded-[10px] bg-neutral-second px-4 py-4">
                    <p className="max-w-240 text-[13px] leading-snug text-neutral-first/60">
                        {label(
                            'rpcms_assign_programme_intro',
                            'Choose a programme, then enrol households in it or withdraw them. A household may be in several programmes, but never two of the same benefit type whose dates overlap. Only households inside the target area are listed. Nobody chooses a partner: each household is served by the partners linked to the programme who work in its zone, and a household no partner serves yet is enrolled all the same and waits for one.',
                        )}
                    </p>
                    {overview ? (
                        <p className="mt-2 text-[13px] text-neutral-first/70">
                            {overview.without_programme}{' '}
                            {label('rpcms_assign_waiting_programme', 'households are in no programme')}
                            {' · '}
                            {overview.assigned}{' '}
                            {label('rpcms_assign_in_some', 'in at least one')}
                            {' · '}
                            {overview.enrolments}{' '}
                            {label('rpcms_assign_enrolments', 'enrolments in all')}
                            {overview.address_incomplete ? (
                                <>
                                    {' · '}
                                    <span className="text-toast-failed">
                                        {overview.address_incomplete}{' '}
                                        {label(
                                            'rpcms_assign_incomplete_count',
                                            'have an address that stops short of the zone',
                                        )}
                                    </span>
                                </>
                            ) : null}
                        </p>
                    ) : null}
                </div>

                <div className="space-y-3 rounded-[10px] bg-neutral-second px-4 py-4">
                    <div className="flex flex-wrap items-end gap-3">
                        <label className="flex flex-col gap-1">
                            <span className="text-[13px] text-neutral-first/60">
                                {label('rpcms_assign_choose_programme', 'Programme')}
                            </span>
                            <Select
                                value={programmeCode}
                                onChange={(event) => {
                                    setProgrammeCode(event.target.value);
                                    setSelected(new Set());
                                    setRefused([]);
                                }}
                                className="min-w-90"
                            >
                                <option value="">
                                    {programmes.length === 0
                                        ? label(
                                              'rpcms_assign_no_programmes',
                                              'PBMS has no active refugee programme',
                                          )
                                        : label('rpcms_assign_pick_programme', 'Choose a programme…')}
                                </option>
                                {programmes.map((p) => (
                                    <option key={p.code} value={p.code}>
                                        {p.code} · {p.name}
                                    </option>
                                ))}
                            </Select>
                        </label>
                        <div className="flex gap-2">
                            {tab('enrol', label('rpcms_assign_mode_enrol', 'Enrol households'))}
                            {tab('enrolled', label('rpcms_assign_mode_enrolled', 'Enrolled · withdraw'))}
                        </div>
                    </div>

                    {programme ? (
                        <div className="space-y-1 text-[13px] text-neutral-first/70">
                            <p>
                                {label('rpcms_assign_benefit', 'Benefit')}:{' '}
                                {programme.benefit_label}
                                {' · '}
                                {programme.starts ?? '…'} – {programme.ends ?? '…'}
                            </p>
                            <p>
                                {label('rpcms_assign_target_area', 'Target area')}:{' '}
                                {programme.target_areas.length
                                    ? programme.target_areas.join(', ')
                                    : label(
                                          'rpcms_assign_no_target_area',
                                          'none set in PBMS — no household can be enrolled in it yet',
                                      )}
                            </p>
                            <p>
                                {label('rpcms_assign_linked_partners', 'Partners')}:{' '}
                                {linked.length
                                    ? linked
                                          .map((ref) => {
                                              const p = partnerNames.get(ref);
                                              if (!p) return ref;
                                              const where = p.location_name ?? p.location_code ?? '-';
                                              return `${p.name} (${where}${
                                                  p.full_address
                                                      ? ''
                                                      : ` — ${label('rpcms_assign_not_zone', 'not a zone: serves nobody')}`
                                              })`;
                                          })
                                          .join('; ')
                                    : label(
                                          'rpcms_assign_no_linked_partner',
                                          'none linked yet — households can still be enrolled, and wait for a partner in their zone',
                                      )}
                            </p>
                            {!withdrawing && (outside > 0 || already > 0) ? (
                                <p className="text-neutral-first/55">
                                    {[
                                        already > 0
                                            ? label(
                                                  'rpcms_assign_already_in',
                                                  '{n} already in this programme',
                                              ).replace('{n}', String(already))
                                            : null,
                                        outside > 0
                                            ? label(
                                                  'rpcms_assign_outside_target',
                                                  '{n} outside its target area',
                                              ).replace('{n}', String(outside))
                                            : null,
                                    ]
                                        .filter(Boolean)
                                        .join(' · ')}
                                    {label('rpcms_assign_not_listed', ' — not listed.')}
                                </p>
                            ) : null}
                        </div>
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
                        anywhereLabel={
                            programme && !withdrawing
                                ? label('rpcms_assign_anywhere_target', 'Anywhere in the target area')
                                : undefined
                        }
                        showAges
                    />

                    {!withdrawing ? (
                        <label className="flex items-center gap-2 text-[13px] text-neutral-first/70">
                            <input
                                type="checkbox"
                                checked={onlyUnenrolled}
                                onChange={(event) => setOnlyUnenrolled(event.target.checked)}
                            />
                            {label(
                                'rpcms_assign_only_unenrolled',
                                'Only households in no programme yet',
                            )}
                        </label>
                    ) : null}

                    {servingError ? (
                        <p className="text-[13px] text-amber-600">
                            {label(
                                'rpcms_assign_serving_unknown',
                                'Who serves these households could not be worked out',
                            )}
                            : {servingError}
                        </p>
                    ) : null}
                </div>

                {refused.length || waiting ? (
                    <div className="rounded-[10px] bg-neutral-second px-4 py-4">
                        {waiting ? (
                            <p className="text-[13px] text-amber-600">
                                {label(
                                    'rpcms_assign_waiting_partner',
                                    '{n} of those enrolled: no partner serves their location yet. They are served as soon as a partner working in their zone is linked to the programme in PBMS.',
                                ).replace('{n}', String(waiting))}
                            </p>
                        ) : null}
                        {refused.length ? (
                            <>
                                <p className="mt-1 text-[14px] font-medium text-neutral-first">
                                    {withdrawing
                                        ? label('rpcms_assign_not_withdrawn', 'Not withdrawn, and why')
                                        : label('rpcms_assign_not_assigned', 'Not enrolled, and why')}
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
                            </>
                        ) : null}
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
                        showServedBy
                        emptyMessage={
                            withdrawing
                                ? programmeCode
                                    ? label(
                                          'rpcms_assign_none_enrolled',
                                          'No household is enrolled in this programme here.',
                                      )
                                    : label(
                                          'rpcms_assign_pick_to_withdraw',
                                          'Choose a programme to see the households enrolled in it.',
                                      )
                                : programmeCode
                                  ? label(
                                        'rpcms_assign_none_in_target',
                                        'No household outside this programme lies inside its target area here. Try a wider location.',
                                    )
                                  : label('rpcms_assign_none_waiting', 'No household matches here.')
                        }
                    />
                </div>

                {/* Stays in view while scrolling a long list. */}
                <div className="sticky bottom-0 z-10 -mx-3 flex flex-wrap items-center gap-3 border-t border-secondary-second bg-secondary-first/95 px-3 py-3 backdrop-blur sm:-mx-6 sm:px-6 lg:-mx-7.5 lg:px-7.5">
                    {withdrawing ? (
                        <>
                            <input
                                value={reason}
                                onChange={(event) => setReason(event.target.value)}
                                placeholder={label(
                                    'rpcms_assign_reason',
                                    'Why are they withdrawn? (kept with the enrolment)',
                                )}
                                className="h-10 min-w-90 flex-1 rounded-[8px] border border-secondary-second bg-neutral-second px-3 text-[14px] text-neutral-first"
                            />
                            <button
                                type="button"
                                disabled={
                                    busy ||
                                    !programmeCode ||
                                    selected.size === 0 ||
                                    reason.trim().length < 3
                                }
                                onClick={() => void withdraw()}
                                className="flex h-10 items-center rounded-[8px] bg-toast-failed px-4 text-[14px] font-medium text-neutral-second disabled:opacity-40"
                            >
                                {busy
                                    ? label('rpcms_assign_working', 'Working…')
                                    : label('rpcms_assign_do_withdraw', 'Withdraw {n} from {programme}')
                                          .replace('{n}', String(selected.size))
                                          .replace(
                                              '{programme}',
                                              programmeCode || label('rpcms_assign_a_programme', 'a programme'),
                                          )}
                            </button>
                        </>
                    ) : (
                        <button
                            type="button"
                            disabled={
                                busy ||
                                !programmeCode ||
                                selected.size === 0 ||
                                programme?.target_areas.length === 0
                            }
                            onClick={() => void enrol()}
                            className="flex h-10 items-center rounded-[8px] bg-primary-second px-4 text-[14px] font-medium text-neutral-second disabled:opacity-40"
                        >
                            {busy
                                ? label('rpcms_assign_working', 'Working…')
                                : label('rpcms_assign_do_programme', 'Enrol {n} in {programme}')
                                      .replace('{n}', String(selected.size))
                                      .replace(
                                          '{programme}',
                                          programmeCode || label('rpcms_assign_a_programme', 'a programme'),
                                      )}
                        </button>
                    )}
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
