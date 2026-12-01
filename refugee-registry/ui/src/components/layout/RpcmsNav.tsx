'use client';

import { useEffect, useRef, useState } from 'react';
import { useTranslations } from 'next-intl';
import { ChevronDown, Menu } from 'lucide-react';

import { Link, usePathname } from '@/i18n/navigation';

/**
 * RPCMS: the app's navigation, drawn inside the platform's header bar.
 *
 * WHY IT EXISTS. The platform staff UI has no navigation at all: a logo that
 * goes home, and a ⋯ menu on each register. The RPCMS screens - the CSV import
 * and the two assignment screens - could only be reached from that ⋯ menu,
 * and the home page linked to none of them, so in a demo the work of the
 * system was three clicks deep and invisible (UI audit, 25 Nov 2026).
 *
 * WHY HERE. The header is a fixed 70px bar and the page's top padding that
 * clears it is set in app/[locale]/layout.tsx. A second row would have meant
 * replacing that file as well, so the links sit IN the existing row, between
 * the logo and the profile controls: one upstream file replaced (Header.tsx,
 * which only renders this), not two.
 *
 * WHAT IT LINKS. The steps of the flow, in order: the two registers, the
 * import, the assignment screens, and the approval queue. Each page still
 * enforces its own permissions; a link is not a permission.
 *
 * Narrow screens get a single "Menu" button with the same list.
 */
interface NavItem {
    key: string;
    fallback: string;
    href: string;
    /** Path prefixes that make this item the current one. */
    match: string[];
    children?: { key: string; fallback: string; href: string }[];
}

const ITEMS: NavItem[] = [
    {
        key: 'rpcms_nav_households',
        fallback: 'Households',
        href: '/register/refugeehousehold',
        match: ['/register/refugeehousehold', '/intake-form/refugeehousehold'],
    },
    {
        key: 'rpcms_nav_partners',
        fallback: 'Partners',
        href: '/register/ngopartner',
        match: ['/register/ngopartner', '/intake-form/ngopartner'],
    },
    {
        key: 'rpcms_nav_import',
        fallback: 'Import',
        href: '/rpcms-import',
        match: ['/rpcms-import'],
    },
    {
        key: 'rpcms_nav_assign',
        fallback: 'Assign',
        href: '/rpcms-assign/partner',
        match: ['/rpcms-assign'],
        children: [
            { key: 'rpcms_assign_to_partner', fallback: 'To a partner', href: '/rpcms-assign/partner' },
            { key: 'rpcms_assign_to_programme', fallback: 'To a programme', href: '/rpcms-assign/programme' },
        ],
    },
    {
        key: 'rpcms_nav_approvals',
        fallback: 'Approvals',
        href: '/tasks/intake-form',
        match: ['/tasks'],
        children: [
            { key: 'rpcms_nav_new_registrations', fallback: 'New registrations', href: '/tasks/intake-form' },
            { key: 'rpcms_nav_changes', fallback: 'Changes to records', href: '/tasks/change-request' },
        ],
    },
];

export default function RpcmsNav() {
    const t = useTranslations();
    const pathname = usePathname() ?? '';
    const label = (key: string, fallback: string) => (t.has(key) ? t(key) : fallback);
    const isCurrent = (item: NavItem) => item.match.some((prefix) => pathname.startsWith(prefix));

    const [openKey, setOpenKey] = useState<string | null>(null);
    const [mobileOpen, setMobileOpen] = useState(false);
    const rootRef = useRef<HTMLDivElement>(null);

    // Close whatever is open on navigation and on a click elsewhere.
    useEffect(() => {
        setOpenKey(null);
        setMobileOpen(false);
    }, [pathname]);
    useEffect(() => {
        const onDown = (event: MouseEvent) => {
            if (rootRef.current && !rootRef.current.contains(event.target as Node)) {
                setOpenKey(null);
                setMobileOpen(false);
            }
        };
        const onKey = (event: KeyboardEvent) => {
            if (event.key === 'Escape') {
                setOpenKey(null);
                setMobileOpen(false);
            }
        };
        document.addEventListener('mousedown', onDown);
        document.addEventListener('keydown', onKey);
        return () => {
            document.removeEventListener('mousedown', onDown);
            document.removeEventListener('keydown', onKey);
        };
    }, []);

    const base =
        'flex h-10 items-center gap-1 rounded-[8px] px-3 text-[15px] font-medium whitespace-nowrap transition-colors';
    const tone = (current: boolean) =>
        current
            ? 'bg-primary-second/12 text-primary-second'
            : 'text-neutral-first/75 hover:bg-secondary-first hover:text-neutral-first';
    const panel =
        'absolute left-0 top-full z-50 mt-1 min-w-52 overflow-hidden rounded-[10px] border border-secondary-second bg-neutral-second py-1 shadow-[0px_4px_10px_0px_rgba(0,0,0,0.15)]';
    const panelItem =
        'block px-4 py-2 text-[14px] text-neutral-first hover:bg-secondary-first';

    return (
        <div ref={rootRef} className="flex items-center">
            {/* Desktop: the links themselves. */}
            <nav aria-label={label('rpcms_nav', 'Main')} className="hidden items-center gap-1 lg:flex">
                {ITEMS.map((item) => {
                    const current = isCurrent(item);
                    if (!item.children) {
                        return (
                            <Link
                                key={item.key}
                                href={item.href}
                                aria-current={current ? 'page' : undefined}
                                className={`${base} ${tone(current)}`}
                            >
                                {label(item.key, item.fallback)}
                            </Link>
                        );
                    }
                    const open = openKey === item.key;
                    return (
                        <div key={item.key} className="relative">
                            <button
                                type="button"
                                aria-expanded={open}
                                aria-haspopup="menu"
                                onClick={() => setOpenKey(open ? null : item.key)}
                                className={`${base} ${tone(current)}`}
                            >
                                {label(item.key, item.fallback)}
                                <ChevronDown size={15} className={`transition-transform ${open ? 'rotate-180' : ''}`} />
                            </button>
                            {open ? (
                                <div role="menu" className={panel}>
                                    {item.children.map((child) => (
                                        <Link
                                            key={child.href}
                                            href={child.href}
                                            role="menuitem"
                                            className={`${panelItem} ${
                                                pathname.startsWith(child.href) ? 'font-medium text-primary-second' : ''
                                            }`}
                                        >
                                            {label(child.key, child.fallback)}
                                        </Link>
                                    ))}
                                </div>
                            ) : null}
                        </div>
                    );
                })}
            </nav>

            {/* Narrow screens: one button, the same list. */}
            <div className="relative lg:hidden">
                <button
                    type="button"
                    aria-expanded={mobileOpen}
                    aria-haspopup="menu"
                    onClick={() => setMobileOpen(!mobileOpen)}
                    className={`${base} ${tone(ITEMS.some(isCurrent))}`}
                >
                    <Menu size={18} />
                    <span className="hidden sm:inline">{label('rpcms_nav_menu', 'Menu')}</span>
                </button>
                {mobileOpen ? (
                    <div role="menu" className={`${panel} min-w-72 whitespace-nowrap`}>
                        {ITEMS.flatMap((item) =>
                            (item.children ?? [{ key: item.key, fallback: item.fallback, href: item.href }]).map(
                                (entry) => (
                                    <Link
                                        key={entry.href}
                                        href={entry.href}
                                        role="menuitem"
                                        className={`${panelItem} ${
                                            pathname.startsWith(entry.href) ? 'font-medium text-primary-second' : ''
                                        }`}
                                    >
                                        {item.children
                                            ? `${label(item.key, item.fallback)} · ${label(entry.key, entry.fallback)}`
                                            : label(entry.key, entry.fallback)}
                                    </Link>
                                ),
                            ),
                        )}
                    </div>
                ) : null}
            </div>
        </div>
    );
}
