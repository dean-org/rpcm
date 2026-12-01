'use client';

import type { SelectHTMLAttributes } from 'react';
import { ChevronDown } from 'lucide-react';

/**
 * A plain <select> drawn the way the platform's own fields are: the same
 * height, border, radius and a chevron, instead of each browser's native
 * arrow. The RPCMS screens used bare selects, so they were the only controls
 * in the app that changed look between Chrome and Firefox.
 *
 * Still a real <select> underneath - keyboard, screen readers and long option
 * lists behave exactly as the browser makes them, which a custom listbox would
 * have to re-earn.
 */
export default function Select({
    className = '',
    invalid = false,
    children,
    ...props
}: SelectHTMLAttributes<HTMLSelectElement> & { invalid?: boolean }) {
    return (
        <span className={`relative inline-flex ${className}`}>
            <select
                {...props}
                className={`h-10 w-full appearance-none rounded-[8px] border bg-neutral-second pl-3 pr-9 text-[14px] text-neutral-first outline-none transition-colors focus:border-primary-second disabled:cursor-not-allowed disabled:opacity-50 ${
                    invalid ? 'border-toast-failed' : 'border-secondary-second'
                }`}
            >
                {children}
            </select>
            <ChevronDown
                size={16}
                aria-hidden="true"
                className="pointer-events-none absolute right-3 top-1/2 -translate-y-1/2 text-neutral-first/50"
            />
        </span>
    );
}
