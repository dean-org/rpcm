# RPCMS — start here

**Read `docs/HANDOVER.md` first.** It explains what this project is, where
everything lives, what is done, what is deliberately not built, and the traps
that cost real time. Then read `refugee-registry/docs/DEMO_GUIDE.md`, which is
the current authoritative description of how to run and demonstrate the system.
For a file-by-file explanation of the whole system (containers, databases,
execution traces, registry ↔ PBMS integration), read `docs/kt/00-INDEX.md`.

In one line: RPCMS coordinates NGO partners serving refugees in Uganda, built
as extensions to two real OpenG2P products — the **registry** (partners,
households, assistance ledger) and **PBMS** (programmes, eligibility, cycles,
entitlements). The deliverable is `refugee-registry/`; the PBMS side lives in
`rpcms-pbms/odoo/g2p_refugee_programme/`.

Five things to know before you touch anything:

- **`refs/` is read-only** — upstream clones for reference. Never edit them.
- **RPCMS records assistance and never pays.** No disbursement list is approved.
- **ProGres v4 is authentication only** (Yes/No + reference + time). No refugee
  profile data is ever stored. All demo data is fictional.
- **Never `docker volume prune`.** The registry database is an anonymous volume,
  and `rpcms-pbms_pbms_pgdata` is live PBMS data despite its retired-looking
  name. No data is in git. `HANDOVER.md` §7 has the full warning.
- `docs/DECISIONS.md` is **partly superseded** (D18 is reversed) and
  `docs/RUNNING.md` has been **deleted**; older docs still link to it.
  `docs/HANDOVER.md` §6 says which docs to trust.

The tree is five directories: `refugee-registry/`, `rpcms-pbms/`, `refs/`,
`dev/` (only the required platform checkout) and `docs/`. Anything pointing you
at `crop-registry/`, `rpcms-registry/`, `rpcms-demo/` or `dev/up.sh` predates
the 19 November 2026 cleanup.

On a new machine run `./setup.sh` first (`docs/SETUP.md`); it fetches `dev/` and,
with `--refs`, `refs/`, which are not in git.

Run it with `cd refugee-registry && ./run.sh` (then `./run.sh demo-seed`).
Check your work with `./run.sh test`.
