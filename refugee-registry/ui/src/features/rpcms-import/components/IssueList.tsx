'use client';

import { useLabel } from '../labels';
import type { ImportIssue } from '../types';

/**
 * Problems, each pointing at the line of the FILE it came from - the number a
 * spreadsheet shows next to the row, so the officer can go and fix it.
 */
export default function IssueList({
    issues,
    title,
}: {
    issues: ImportIssue[];
    title?: string;
}) {
    const label = useLabel();
    if (issues.length === 0) return null;

    return (
        <div className="rounded-[10px] border border-toast-failed/40 bg-toast-failed/5 px-4 py-3">
            <div className="text-[14px] font-medium text-neutral-first">
                {title ??
                    label('rpcms_import_problems', 'What needs fixing in the file')}
            </div>
            <ul className="mt-2 space-y-1.5">
                {issues.map((issue, index) => (
                    <li
                        key={`${issue.line ?? 'file'}-${issue.column ?? ''}-${index}`}
                        className="text-[13px] leading-snug text-neutral-first/80"
                    >
                        {issue.line !== null ? (
                            <span className="font-medium">
                                {label('rpcms_import_line', 'Line')} {issue.line}
                                {issue.column ? ` · ${issue.column}` : ''}
                                {' — '}
                            </span>
                        ) : null}
                        {issue.message}
                    </li>
                ))}
            </ul>
        </div>
    );
}
