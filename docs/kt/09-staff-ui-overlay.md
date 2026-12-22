# 09 — The staff UI and the RPCMS overlay

## 1. Which UI is this?

The registry's staff portal (`:3000`) is the **platform's own Next.js app**
(Next 16, React 19, TypeScript strict). In this stack it is **built from source**
— the platform gate builds `func-gate-rp-staff-ui` from
`dev/ref-stack/registry-platform/ui/staff-ui`. That is what makes RPCMS screens
inside it possible without forking the platform.

Its server-side route handlers (`src/app/api/**/route.ts`) call
`BACKEND_API_URL=http://staff-api:8000` — which resolves to **our**
`refugee-registry-staff-api` (02 §Aliases). So every existing screen already
serves RPCMS registers, forms and approvals with no UI change. The overlay is
only for the bulk import.

## 2. The overlay mechanism

`refugee-registry/ui/` mirrors the staff-ui tree. `./run.sh ui` (`staff_ui()` in
`run.sh`):

```
rm -rf refugee-registry/.ui-build
tar  dev/ref-stack/registry-platform/ui/staff-ui  (minus node_modules, .next)  →  .ui-build/
tar  refugee-registry/ui  (minus README.md)                                     →  .ui-build/   (overwrites)
docker compose --profile ui build staff-ui          FROM .ui-build/Dockerfile (the platform's)
docker compose -p func-gate-rp … stop staff-ui      the platform's UI frees port 3000
docker compose --profile ui up -d staff-ui          → refugee-registry-staff-ui on :3000
```

* The platform checkout is **never written to**.
* `package.json`/`package-lock.json` are not overlaid, so Docker reuses the
  cached `npm ci` layer and only `npm run build` re-runs (about a minute). One
  URL in them is rewritten on every build (22 Dec 2026):
  `@openg2p/notification`'s tarball was deleted from upstream's `develop`
  branch, so it is pinned to the same file at commit `01c678ab` (same sha512).
  See `ui/README.md`.
* `.ui-build/` is generated (git-ignored). Never edit it.
* The compose service `staff-ui` is behind **profile `ui`**: `./run.sh start`
  never *builds* it (that is `./run.sh ui`), but once the image exists
  `./run.sh start` does *start* it and stops the platform's — see below.
  `./run.sh stop` stops it.
* Its environment mirrors the platform UI's exactly (cookie domain, Keycloak
  logout URL, `APP_URL`), because sessions and redirects are issued for those URLs.

### Who owns port 3000 across a restart

`./run.sh start` decides from the **image**: if `refugee-registry-staff-ui:local`
exists, it stops the platform's UI and starts ours; otherwise it restarts the
platform's. So once you have run `./run.sh ui`, the RPCMS screens survive every
`./run.sh stop` / `./run.sh` cycle and every reboot.

**This was broken until 24 Nov 2026.** `start()` ran
`docker compose down --remove-orphans`, which removes our UI because it is in
the `ui` profile, and the following `up -d` does not include that profile. The
guard then tested for a *running* `refugee-registry-staff-ui`, which at that
point could never be true, so `./run.sh` quietly restarted the platform's stock
UI instead — and the *Import from file* entries vanished with no error anywhere.
`./run.sh status` now states which UI holds the port.

**To go back to the platform's UI on purpose:**
`docker stop refugee-registry-staff-ui && docker start func-gate-rp-staff-ui-1`
(the next `./run.sh` will put ours back).

## 3. What the overlay contains

### 3.1 Five upstream files, replaced (copied at platform commit `1c042e2`)

Every RPCMS line inside them is marked `RPCMS:`. These are **the only things to
re-check when the platform UI is upgraded.**

| File | Draws | Change |
|---|---|---|
| `src/components/ui/AddNewDropdown.tsx` | the **Create new submission** button on `/intake-form/<register>` | Under *Import from file*, for register `RefugeeHousehold` only, adds *Upload and check a CSV* (→ `/rpcms-import`) and *Download CSV template*, above any configured imports. "No options available" now only when there truly are none. **Also (25 Nov 2026)**: the *Import from verifiable credentials* group is left out while no credential is configured — it was a permanent "No options available" |
| `src/components/layout/Header.tsx` (25 Nov 2026) | the fixed header bar on every page | Renders `<RpcmsNav />` between the logo and the profile controls, in the existing 70px row; the logo link loses `flex-1` so the links follow it. Nothing else changed. A second row was avoided on purpose: the padding that clears the header is in `app/[locale]/layout.tsx`, which would then have to be replaced too |
| `src/features/register/hooks/useRegisterIntakeMenuItems.ts` | the register's **⋯** menu on `/register/<register>` | The same two entries inside the existing *Import from file* group, **plus** an *Assign households* group (one entry, *To a programme* — enrol and withdraw, since 8 Dec 2026) — a group of its own, because assignment is neither an import nor a submission. The empty *Import from verifiable credentials* group is left out, as in `AddNewDropdown.tsx` |

| `src/app/api/register/get-export-queue-records/route.ts` (9 Dec 2026) | the register's export list (*Export* → the queue panel's **Download**) | Each completed export's `file_presigned_url` is replaced by `/api/rpcms-export-file/<export_id>`. The platform's link is signed for `http://minio:9000`, which only exists inside Docker, so **Download** failed in the browser for every export. The new route `src/app/api/rpcms-export-file/[exportId]/route.ts` (`requireAuth`; the link is looked up in the backend's `get_export_queue_records` for this user, never taken from the browser) streams the file from MinIO with a `register-export-<id>.<ext>` name; 404 in words if the export is not ready, expired or not the user's |

| `src/features/intake-form/components/IntakeFormSubmissionView.tsx` (22 Dec 2026) | one intake submission, `/intake-form/<register>/submission/<id>` (and the same view under Approvals) | Under the header of a **rejected partner registration** (form `refugee_ngo_partner_intake`, FINAL, REJECTED, user may edit submissions) draws `<CorrectAndResubmit />`. One import and one block; the rest is upstream |

*Import from file* is drawn by **two different components** — patching one left
the feature missing from the other screen.

Why not a configuration row instead? The platform fills *Import from file* from
`g2p_registry_import_file_configurations`, and every row there opens the
platform's `ImportModal`, which sends the file to `import_file_process_worker`
(no pre-checks; one bad row fails the file). That table is **empty on purpose**.

### 3.2 New files (collide with nothing upstream)

| File | Role |
|---|---|
| `src/app/api/rpcms-import/[...path]/route.ts` | **Pass-through** to `http://staff-api:8000/rpcms-household-import/<path>`: forwards method, raw body (multipart boundary intact) and status; streams `text/csv` downloads; adds the session via `requireAuth`. Refuses any path segment not matching `^[A-Za-z0-9_.-]+$`. *Not* `proxyToBackend`, which forces POST, wraps a G2P envelope and parses JSON |
| `src/app/[locale]/rpcms-import/page.tsx` | **Household imports**: batch list, *Download CSV template*, *Upload a CSV* |
| `src/app/[locale]/rpcms-import/[batchId]/page.tsx` | **One batch**: next step, the column-matching panel, then (once matched) counts, households table with ProGres answers, the file line by line; *Authenticate with ProGres v4* and *Register for approval* (each one household per request, with Stop), *Discard*, and — once anything is submitted — *Assign households to a programme →* |
| `src/features/rpcms-import/components/ColumnMapper.tsx` | **The matching screen.** One row per field of the intake form, each with a dropdown of the file's columns and a sample of that column's values. A column already used is offered as disabled, so the same column cannot fill two fields. Required fields that are still unmatched are outlined and listed, and *Apply* stays disabled until they are matched. *Remember this for the next file with the same columns* saves the mapping |
| `src/features/rpcms-import/api.ts` | Client calls to `/api/rpcms-import/*`. `upload` treats 422 as a result (a refused file is still a stored batch). Adds CSRF headers like the rest of the app |
| `src/features/rpcms-import/types.ts` | TypeScript shapes of the API's JSON |
| `src/features/rpcms-import/labels.ts` | `useLabel()` = `t.has(key) ? t(key) : 'English'`; state labels and tones |
| `src/features/rpcms-import/hooks/useSequentialRun.ts` | Loop: call a step, redraw, repeat until it returns 0 remaining or Stop is pressed |
| `src/features/rpcms-import/components/*.tsx` | `BatchStats`, `HouseholdTable`, `LineTable`, `IssueList`, `ColumnMapper` — built on the platform's `DataTable` and Tailwind tokens. **`ProgrammeMapper` is gone** (24 Nov 2026), with the programme step it drove. **25 Nov 2026 UI pass:** `BatchStats` shows four tiles always and the rest only when non-zero; `ColumnMapper` folds to one line once applied; the tables' reason column opts back into wrapping (the platform's `DataTable` sets every cell `whitespace-nowrap`, which pushed it off the page); locations by name with the code beneath; states in words (`BATCH_STATE_LABEL`, `PROGRES_ANSWER` in `labels.ts`) instead of enums; the batch page fills the button for whatever is next |
| `src/components/layout/RpcmsNav.tsx` | **The app's navigation** (new file; collides with nothing): *Households* (`/register/refugeehousehold`), *Partners* (`/register/ngopartner`), *Import* (`/rpcms-import`), *Assign* (`/rpcms-assign/programme`; a plain link since 8 Dec 2026), *Approvals ▾* (new registrations `/tasks/intake-form` / changes to records `/tasks/change-request`). The current section is highlighted (`aria-current`); dropdowns close on navigation, outside click and Escape; below `lg` it is one *Menu* button with the same list. Links are not permissions — each page still enforces its own |
| `src/features/rpcms-assign/components/Select.tsx` | A real `<select>` drawn like the platform's fields (height, border, chevron) — the RPCMS screens were the only controls that changed look per browser. Used by the assignment screen and the column mapper |
| `src/app/api/rpcms-assign/[...path]/route.ts` | The same pass-through, to `/rpcms-assignment/<path>`. Simpler: nothing here is multipart and nothing comes back as a file |
| `src/app/[locale]/rpcms-assign/programme/page.tsx` | **Assign households** — the only assignment screen since 8 Dec 2026 (the partner screen `rpcms-assign/partner` is deleted). **Two modes** over one chosen programme (8 Dec 2026, rewritten): **Enrol households** and **Enrolled · withdraw**. Programme first: its benefit, its dates, its target area and its linked partners, with where each works. *Enrol*: the list holds only households inside the target area and not yet in it, and says how many it left out as *already enrolled* and *outside the target area*; a checkbox *Only households in no programme yet*; the button reads *Enrol N in PRG-…*. *Enrolled · withdraw*: the households in the programme, a required reason (at least 3 characters) and a red *Withdraw* button; they stay in their other programmes. Location, ID search and *has a member aged* filters. Each row's *Served by* shows the partners that would serve it — shared, or *No partner serves this location yet* — and a red note when its address stops above the zone. After enrolling, a line says how many were already in another programme and how many have no partner yet. Every refusal — including *the same benefit twice* — is listed by household with its reason |
| `src/features/rpcms-assign/components/FilterBar.tsx` | Location, ID search and the optional age range, with the note that a location matches the households in it and in every place inside it (it looks down only; every address reaches the zone) |
| `src/features/rpcms-assign/components/HouseholdPicker.tsx` | The table with a checkbox per row: Household ID with the head's ProGres ID under it; *People* with *N aged 60+* when there are any; **Programmes** — every programme it is ACTIVE in, and a red note when enrolling it in the chosen one would give **the same benefit twice** (`clash`, from the server; the server refuses it again on submit); and (with `showServedBy`) the `ServedBy` cell — amber *No partner serves this location yet*, the one partner of the zone, or — when two partners are left in one zone from before the one-partner-per-zone rule (10 Dec 2026) — both names under a red *Two partners in one zone* clash note. *Select all* means **this page** and says so — a button that silently meant "all two thousand the filter matches" is the easiest way to enrol nine hundred households in the wrong programme |
| `src/features/rpcms-assign/{api,types,labels}.ts` | As the import's, against `/api/rpcms-assign/*`. `api.ts` has `assignProgramme` and `withdrawProgramme(code, households, reason)`; `types.ts` carries `programmes: string[]`, `clash`, `number_of_elderly_members`, `already_enrolled`, `AssignResult.action` / `in_other_programmes` and `WithdrawResult` |
| `src/features/rpcms-partner-correction/CorrectAndResubmit.tsx` | **Correct and resubmit** (22 Dec 2026): a line saying the registration was rejected and the button. POSTs to the route below, toasts *Correction started…* or *A correction is already open…*, and opens the draft at `/intake-form/<register>/submission/<new id>`, where the platform's own draft editing takes over |
| `src/app/api/rpcms-partner-correction/[submissionId]/route.ts` | Pass-through, POST only, to `/rpcms-partner-correction/<id>`; the id must match `^[A-Za-z0-9-]+$` |
| `README.md` | The overlay's own notes |

## 4. The authentication chain (why "AWE_BEARER_TOKEN_REQUIRED" can happen)

```
Keycloak login (OIDC, realm staff)  → IAM callback sets httpOnly cookies on localhost:
    X-Access-Token, X-ID-Token, X-Session-Id, X-CSRF-Token
browser → /api/rpcms-import/batches/<id>/submit?limit=1      (same origin, cookies sent)
route.ts → requireAuth(req)  → buildBackendAuthHeaders:
    Authorization: Bearer <X-Access-Token>, Cookie: …, X-CSRF-Token
→ staff API  ValidateAndRefreshTokenMiddleware → request.state.auth
→ bulk_import/controller.py submit():
    bearer_from_request(request), requester_sub_from_request(request)
→ service.submit(..., bearer_token=…) → _submit_one → finalize_submission(bearer_token=…)
→ G2PAweIntegrationService.start_intake_submission_workflow → _require_bearer → AWE
```

Lose the token anywhere along that chain and finalizing fails with
`AWE_BEARER_TOKEN_REQUIRED`. A script has no staff session at all, which is why
`./run.sh import submit` warns before submitting (05 Trace F).

## 5. Labels and translation

The UI reads labels from the registry's `registry_languages` table. The RPCMS
keys (`rpcms_import_*`) are not seeded yet, so every string falls back to the
English in the code. Seeding them later translates the screens with no code change.

## 6. Debugging the UI

| Symptom | Look at |
|---|---|
| *Import from file* says "No options available", or the import entries disappeared | **The platform's stock UI is on :3000, not ours.** `./run.sh status` says which; `docker ps \| grep staff-ui` confirms. First time: `./run.sh ui`. Afterwards `./run.sh` keeps ours (§Who owns port 3000). Also check you are on the `RefugeeHousehold` register — the entries appear there only |
| Every `/api/rpcms-import/*` call is 401 | Not logged in, or the session cookie expired; log in again |
| 503 "The registry API could not be reached" | `refugee-registry-staff-api` is down |
| 404 on `/rpcms-household-import/*` from the staff API | The extension's controller was not mounted (`post_init`) or the image predates the feature — rebuild staff-api |
| Build fails in `./run.sh ui` | TypeScript error in the overlay; the build log names the file and line |
| Logs | `docker logs refugee-registry-staff-ui` (route handlers) and `refugee-registry-staff-api` |
