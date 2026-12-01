'use client';

import { useTranslations } from 'next-intl';

/**
 * The staff UI reads its labels from the registry's own `registry_languages`
 * table, so a key that has not been seeded yet simply is not there. Every
 * string on these screens therefore asks for the key and falls back to the
 * English, which is how the rest of this UI does it too.
 */
export function useLabel() {
    const t = useTranslations();
    return (key: string, fallback: string) => (t.has(key) ? t(key) : fallback);
}

export function formatWhen(value: string | null): string {
    if (!value) return '-';
    const when = new Date(value);
    if (Number.isNaN(when.getTime())) return value;
    return when.toLocaleDateString();
}

/** One screenful. The API pages; so does the table. */
export const PAGE_SIZE = 200;
