# RPCMS screens for the staff UI

This is an **overlay** on the OpenG2P registry staff portal UI, not a fork of
it. `../run.sh ui` copies the platform's `ui/staff-ui` into
`refugee-registry/.ui-build/`, copies this tree over the top, and builds the
image from the result. The platform checkout is never written to, and nothing
here needs the platform's `npm ci` to run again — only the Next build.

## Why there is a patch at all

The staff portal already has "Import from file" under a register, and it is
not what RPCMS needs: it hands the file to `import_file_process_worker`, which
ingests each row with no pre-check, logs a row number and a timestamp, and
wraps the whole loop in one `try/except` so one bad row fails the file. See
`refugee-extension/.../bulk_import/service.py` for the longer version.

The screens here drive the extension's own staged import instead: gates, a
column-matching step against the form's own fields, a ProGres v4 pass that goes
one household at a time in front of the officer, and then submission through
the platform's own intake service.

There is a second set of screens under `src/app/[locale]/rpcms-assign/` and
`src/features/rpcms-assign/`, with their own pass-through at
`src/app/api/rpcms-assign/`. They are not an import: one screen assigns households
that are already in the register to a programme (since 8 Dec 2026 nobody
assigns a partner - the partners serving a household follow from its zone).
Both collide with nothing upstream.

## One dependency is repinned at build time

The platform pins `@openg2p/notification` to
`github.com/OpenG2P/notifications/raw/refs/heads/develop/client/openg2p-notification-0.1.0.tgz`.
Upstream deleted that file on 17 Nov 2026, when the client became a release
asset, so `npm ci` failed with a 404. `../run.sh ui` rewrites that one URL in
the build context's `package.json` and `package-lock.json` to the same file at
commit `01c678ab`. The bytes are identical and the lockfile's sha512 still
matches. Upstream's `1.0.0` release is a newer, different package. When the
platform moves its own pin, the `sed` matches nothing and can be removed.

## What is new, and what is patched

Everything under `src/app/[locale]/rpcms-import/`, `src/app/api/rpcms-import/`
and `src/features/rpcms-import/` is **new** and collides with nothing upstream.

**Five upstream files are replaced**, and they are the only things to re-check
when the platform UI is updated. All are copied from registry-platform at
`1c042e2`, and every RPCMS line in them is marked `RPCMS:`.

    src/components/ui/AddNewDropdown.tsx
    src/features/register/hooks/useRegisterIntakeMenuItems.ts
    src/components/layout/Header.tsx          (since 25 Nov 2026)
    src/app/api/register/get-export-queue-records/route.ts   (since 9 Dec 2026)
    src/features/intake-form/components/IntakeFormSubmissionView.tsx   (since 22 Dec 2026)

`IntakeFormSubmissionView.tsx` draws **Correct and resubmit** under the header
of a *rejected partner registration* (only the partner form, only REJECTED,
only for a user who may edit submissions). The approval workflow can approve,
reject or abstain but never send back, so a partner rejected for a wrong URSB
or NGO Bureau number was a dead end. The button asks the registry for a NEW
draft with everything the partner typed copied over - or the correction
already open, if there is one - and opens it for editing; the rejected
submission is not changed. The replaced file differs from upstream by one
import and one block. The button is the **new** file
`src/features/rpcms-partner-correction/CorrectAndResubmit.tsx`, and its
pass-through is the **new** route
`src/app/api/rpcms-partner-correction/[submissionId]/route.ts` (POST only,
one submission id). The backend is `refugee-extension/.../partner_correction/`.

`get-export-queue-records/route.ts` fixes the register's **Export → Download**.
The platform signs each export's download link for MinIO's in-network address
(`http://minio:9000/...`), which a browser cannot reach, so every download
failed although the export itself had completed. The replaced route hands the
browser `/api/rpcms-export-file/<export_id>` instead, and that **new** route
(`src/app/api/rpcms-export-file/[exportId]/route.ts`) looks the real link up in
the backend's list of *this user's* exports and streams the file from inside
the network. The link is never taken from the browser, so the route cannot be
used to fetch anything else. The rewrite cannot happen in the link itself: the
signature covers the host.

`Header.tsx` only renders the app's navigation - *Households, Partners, Import,
Assign, Approvals ▾* - which lives in the **new** file
`src/components/layout/RpcmsNav.tsx`, so the replaced file differs from upstream
by an import, one changed class on the logo link and one `<RpcmsNav />`. The
links sit inside the existing 70px header row: a second row would have meant
also replacing `app/[locale]/layout.tsx`, which sets the padding that clears the
header. The platform had no navigation at all, so the RPCMS screens were
reachable only from a register's ⋯ menu.

The first two are two different renderings of the same menu, and **"Import from file"
appears in both**, so both had to be patched or the feature is missing from
whichever screen the user happens to be on:

| File | Where it draws | Reached from |
|---|---|---|
| `AddNewDropdown.tsx` | the **Create new submission** button | `/intake-form/<register>` |
| `useRegisterIntakeMenuItems.ts` | the register's ⋯ menu | `/register/<register>` |

In both, the two RPCMS import entries go **inside the existing "Import from
file" group**, not in a group of their own. Both files also leave out the
*Import from verifiable credentials* group while no credential is configured
(it only ever said "No options available"); it comes back by itself if one is.
`useRegisterIntakeMenuItems.ts`
additionally gets a group of its own, **"Assign households"**, because
assignment is neither an import nor a new submission. For the refugee household register the
staged import *is* its import from file; anything else leaves that button
saying "No options available", because RPCMS has no
`g2p_registry_import_file_configurations` row and wants none — a row there
drives `import_file_process_worker`.

A configured row, if one is ever added, still works and still opens the
platform's own `ImportModal`; the RPCMS entries simply sit above it.

(`src/app/[locale]/configuration/registers/[registerId]/page.tsx` also opens
`ImportModal`, but that is the admin screen for managing those configuration
rows, not a way in to importing. It is deliberately untouched.)

## Labels

Every string goes through `t.has(key) ? t(key) : 'English'`. The staff UI reads
its labels from the registry's own `registry_languages` table, so a label can
be given a translation later by seeding it, and until then the English reads
correctly. No message catalogue is shipped here.
