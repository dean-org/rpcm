'use client';

import type { AssignLocation } from '../types';
import { useLabel } from '../labels';
import Select from './Select';

/**
 * The filters both assignment screens offer.
 *
 * LOCATION is the important one. A household may be recorded at any level of
 * the hierarchy - one file gives a village, the next gives only the region -
 * so the API matches a household at, below OR above the place chosen. The
 * helptext says so, because a filter that quietly returns more than the place
 * asked for would otherwise look broken.
 *
 * AGE is a property of the people, so it reads as "has a member aged", which
 * is what "a programme for households with an elderly member" actually means.
 */
export default function FilterBar({
    locations,
    locationCode,
    onLocation,
    search,
    onSearch,
    minAge,
    maxAge,
    onAges,
    showAges = false,
    anywhereLabel,
    locationHelp,
}: {
    locations: AssignLocation[];
    locationCode: string;
    onLocation: (code: string) => void;
    search: string;
    onSearch: (text: string) => void;
    minAge: string;
    maxAge: string;
    onAges: (min: string, max: string) => void;
    showAges?: boolean;
    /** What "no location filter" means here - "Anywhere in Kyaka II" once a
     * partner has narrowed the list to its own area. */
    anywhereLabel?: string;
    /** Replaces the note about coarse households; null hides it. Once a
     * partner is chosen it is no longer true - only households inside the
     * partner's area are listed - so the partner screen turns it off. */
    locationHelp?: string | null;
}) {
    const label = useLabel();
    const field =
        'h-10 rounded-[8px] border border-secondary-second bg-neutral-second px-3 text-[14px] text-neutral-first';

    return (
        <div className="flex flex-wrap items-end gap-3">
            <label className="flex flex-col gap-1">
                <span className="text-[13px] text-neutral-first/60">
                    {label('rpcms_assign_location', 'Location')}
                </span>
                <Select
                    value={locationCode}
                    onChange={(event) => onLocation(event.target.value)}
                    className="min-w-70"
                >
                    <option value="">
                        {anywhereLabel ?? label('rpcms_assign_anywhere', 'Anywhere')}
                    </option>
                    {locations.map((place) => (
                        <option key={place.code} value={place.code}>
                            {place.complete_name}
                        </option>
                    ))}
                </Select>
            </label>

            <label className="flex flex-col gap-1">
                <span className="text-[13px] text-neutral-first/60">
                    {label('rpcms_assign_search', 'ID')}
                </span>
                <input
                    value={search}
                    onChange={(event) => onSearch(event.target.value)}
                    placeholder={label('rpcms_assign_search_hint', 'Find an ID')}
                    className={`${field} w-45`}
                />
            </label>

            {showAges ? (
                <label className="flex flex-col gap-1">
                    <span className="text-[13px] text-neutral-first/60">
                        {label('rpcms_assign_age', 'Has a member aged')}
                    </span>
                    <div className="flex items-center gap-2">
                        <input
                            value={minAge}
                            inputMode="numeric"
                            onChange={(event) => onAges(event.target.value, maxAge)}
                            placeholder={label('rpcms_assign_age_from', 'from')}
                            className={`${field} w-20`}
                        />
                        <span className="text-[13px] text-neutral-first/50">–</span>
                        <input
                            value={maxAge}
                            inputMode="numeric"
                            onChange={(event) => onAges(minAge, event.target.value)}
                            placeholder={label('rpcms_assign_age_to', 'to')}
                            className={`${field} w-20`}
                        />
                    </div>
                </label>
            ) : null}

            {locationHelp === null ? null : (
                <p className="max-w-150 pb-2 text-[12px] leading-snug text-neutral-first/50">
                    {locationHelp ??
                        label(
                            'rpcms_assign_location_help',
                            'A location also matches households recorded above it: a household entered only as a region belongs to every zone inside it, so it is shown here too.',
                        )}
                </p>
            )}
        </div>
    );
}
