# Setup guide for new developers

How to get RPCMS running on your own machine from a fresh clone, and how to work
on it day to day. Everything runs in Docker. You do not install Odoo, PostgreSQL,
Keycloak or Node.

Already running? Go to the [demo guide](../refugee-registry/docs/DEMO_GUIDE.md)
for how to use it.

---

## 1. What you need

### Machine

| | Needed |
|---|---|
| Operating system | Linux. This is where it is developed and tested |
| | Windows: use **WSL2** with Ubuntu and clone **inside** WSL, not under `/mnt/c`. Not tested |
| | macOS: should work with Docker Desktop. Not tested |
| CPU | **amd64 (Intel/AMD)**. The OpenG2P images are amd64 only, so Apple Silicon has to emulate them, slowly |
| Memory | 16 GB recommended. The running system uses about 7 GB |
| Disk | About 30 GB free |
| Internet | Needed for the first run (Docker Hub, Quay, GitHub, PyPI, npm) |

### Software

| Tool | Version | Why |
|---|---|---|
| Docker Engine | Recent (tested on 29.9) | Runs everything |
| Docker Compose | **v2 or later**, as `docker compose` (tested on 5.6) | The old `docker-compose` will not do |
| Git | Any recent | |
| Python 3 | Tested on 3.14 | Small helper scripts on your machine |
| Python `venv` | | Debian/Ubuntu: a separate package, see below |
| `curl`, `tar`, Bash | | Used by the scripts |

On Ubuntu or Debian:

```bash
sudo apt update
sudo apt install -y git curl python3 python3-venv
```

Install Docker from the [official instructions](https://docs.docker.com/engine/install/),
then let your user run it without `sudo`, and log out and in again:

```bash
sudo usermod -aG docker $USER
```

### Ports that must be free

`3000`, `8080`, `15432`, `15433`, `18069`, `18070`, `18080`–`18083`,
`18090`–`18093`, `18101`–`18104`

Only for `./run.sh esignet` (biometric authentication at distribution):
`18110`, `18112` and `4501` (on 127.0.0.1). eSignet needs about 1.3 GB more memory
and about 1.2 GB of images; the first build takes about 2 minutes.

---

## 2. First run

**1. Clone**

```bash
git clone <repository-url> rpcms
cd rpcms
```

**2. Run setup**

```bash
./setup.sh
```

It checks your machine and tells you what is missing. It then downloads the
OpenG2P registry platform, at the exact version this project is pinned to, into
`dev/ref-stack/`, and applies the one patch in `patches/`. RPCMS cannot start
without it. It is safe to run again.

Optional: `./setup.sh --refs` also downloads the OpenG2P sources into `refs/`
for reading. Nothing needs them to run. Never edit them.

**3. Add one line to `/etc/hosts`** (once per machine)

```bash
echo '127.0.0.1 keycloak' | sudo tee -a /etc/hosts
```

Without it, logging in to the registry fails. If your browser runs on Windows and
the project in WSL, also add the line to
`C:\Windows\System32\drivers\etc\hosts`.

**4. Start everything**

```bash
cd refugee-registry
./run.sh
```

The first run downloads several gigabytes and builds images, so it can take a
long time on a slow connection. If a download times out, run `./run.sh` again
(but see *The first run stopped halfway* in section 6).

**5. Build the RPCMS screens** (first time only)

```bash
./run.sh ui
```

Until you do this, port 3000 serves OpenG2P's own UI, **without** the RPCMS
import and assignment screen.

**6. Load the demo data**

```bash
./run.sh demo-seed
```

All of it is fictional. It is safe to run again: it never overwrites a record.

---

## 3. Check that it works

| Open | Address | Login |
|---|---|---|
| Registry | http://localhost:3000 | `admin` / `admin` |
| PBMS (Odoo) | http://localhost:18069/web | `admin` / `admin` |
| Registry staff API | http://localhost:18082/docs | |
| PBMS staff API | http://localhost:18070/docs | |
| Mock ProGres v4 | http://localhost:18101/docs | |
| Mock URSB / NGO Bureau / UGPass | ports 18102 / 18103 / 18104 | |
| Keycloak admin | http://localhost:18080 | `admin` / `admin` |

After `demo-seed` you should find:

- **Registry:** 4 partners and 24 households, 10 of them not yet assigned.
- **PBMS › Programs:** `PRG-2026-001`, with 5 of 8 households eligible, cycle
  2026-11 active and UGX 750,000 assigned; and `PRG-2026-002`, ready for you to
  run eligibility.

Run the tests:

```bash
./run.sh test                    # registry: 293 passed, 6 skipped

cd ../rpcms-pbms                 # PBMS: 41 passed
docker run --rm -v "$PWD:/w:ro" -w /w --entrypoint sh refugee-pbms-celery:local \
  -c 'pip install -q pytest pyyaml && python -m pytest test -q -p no:cacheprovider'

# PBMS addons, inside Odoo (32 tests: the eSignet callback's checks and the
# distribution rules). Each test rolls back; -u is the same upgrade ./run.sh pbms does.
docker exec refugee-pbms-odoo odoo -c /etc/odoo/odoo.conf -d pbms --no-http --workers 0 \
  --max-cron-threads 0 --stop-after-init --test-enable \
  -u g2p_beneficiary_authentication,g2p_refugee_programme \
  --test-tags /g2p_beneficiary_authentication,/g2p_refugee_programme 2>&1 | grep tests.result
```

---

## 4. Everyday commands

Run these from `refugee-registry/`.

| Command | What it does |
|---|---|
| `./run.sh` | Start everything, rebuilding what changed. Data is kept |
| `./run.sh stop` | Stop everything. Data is kept |
| `./run.sh status` | What is running, and the addresses |
| `./run.sh pbms` | Rebuild PBMS and upgrade the RPCMS addons |
| `./run.sh ui` | Rebuild the registry UI |
| `./run.sh seed` | Apply changed forms and sections |
| `./run.sh test` | Run the registry tests |
| `./run.sh reset-demo` | Show what a demo reset would remove. Add `--yes` to do it |
| `./run.sh esignet` | Start eSignet + MOCK BIMS, build the MOCK scanner (MOSIP MockMDS), and register PBMS with eSignet (not started by `./run.sh`) |
| `./run.sh scanner` | The MOCK scanner, in a terminal of its own: at every Scan and Verify it asks there who is at the scanner. Ctrl+C stops it |
| `./run.sh esignet-check` | One biometric login through eSignet, without a browser |
| `./run.sh esignet-stop` | Stop eSignet. Data is kept |

### After changing code

The code is **copied into the images**, so an edit does nothing until you rebuild.

| You changed | Then run |
|---|---|
| `refugee-registry/refugee-extension/` (Python) | `./run.sh` |
| The forms, in `scripts/generate_register_metadata.py` | `python3 scripts/generate_register_metadata.py`, then `./run.sh seed` |
| `refugee-registry/ui/` | `./run.sh ui` |
| `rpcms-pbms/odoo/` (PBMS addons) | `./run.sh pbms` |
| `rpcms-pbms/extensions/` (registry adapter) | `./run.sh pbms` |
| `refugee-registry/mocks/` | `./run.sh` (and `./run.sh esignet` for BIMS and the scanner) |
| `mocks/data/progres_individuals.json` (IDs added) | `./run.sh` and `./run.sh esignet`, then restart `./run.sh scanner` (the scanner's synthetic biometrics are made during the build) |
| `refugee-registry/seed/master_data.sql` | `./run.sh seed-master-data`, then `./run.sh pbms` |

---

## 5. Protect your data

The databases live in Docker volumes on your machine. They are not in Git, and
there is no other copy.

- **Never run `docker volume prune`.** It can delete the databases. eSignet's
  two volumes (`refugee-esignet_esignet_pgdata`, `refugee-esignet_esignet_keystore`)
  belong together: losing only the keystore leaves eSignet's keys unreadable.
- **Never run OpenG2P's `run-compose-gate.sh` yourself.** It begins by deleting
  the platform's volumes. `run.sh` calls it only the first time.
- To stop, use `./run.sh stop`, not `docker compose down`. If the platform's
  containers are removed, the next `./run.sh` treats the machine as new and
  starts with an empty registry.

---

## 6. When something goes wrong

| You see | Do this |
|---|---|
| `No platform stack at …` | Run `./setup.sh` in the project root |
| Login goes to `keycloak:8080` and fails | Add the `/etc/hosts` line (step 3) |
| Login works but the registry says you have no permission | Run `./run.sh seed`. If it prints a warning about `admin/admin`, log in as `func-ft-e2e` / `func-ft-e2e-pass` |
| Port 3000 has no Import or Assign screens | Run `./run.sh ui` |
| `port is already allocated` | Another program holds the port. `./setup.sh --check` names it, as long as RPCMS is stopped and not yet created |
| `permission denied … docker.sock` | Add yourself to the `docker` group and log in again |
| `ensurepip is not available` | `sudo apt install python3-venv` |
| PBMS is slow to start | The first start builds its database. `docker logs -f refugee-pbms-odoo` shows progress; then run `./run.sh` again |
| A build or download times out | Run the same command again |
| `bad interpreter` or `\r: command not found` | Windows line endings. Clone again inside WSL |
| Your change does not show | Rebuild: see *After changing code* |

### The first run stopped halfway

If the very first `./run.sh` fails while creating the OpenG2P platform, the next
run finds its half-made containers and does not finish building them. **Only if
you have no data you want to keep**, start the platform again from nothing:

```bash
cd refugee-registry
./run.sh stop
docker compose -p func-gate-rp \
  -f ../dev/ref-stack/registry-platform/functional-testing/docker/docker-compose.gate.yaml \
  down -v        # DELETES the registry, Master Data and login databases
./run.sh
```

More: [docs/kt/12-debugging-playbook.md](kt/12-debugging-playbook.md).

---

## 7. How it fits together

```
 Registry :3000                              PBMS (Odoo) :18069
 partners, households, assignment            programmes, eligibility,
        │                                    cycles, entitlements
        │   ◄── PBMS reads households ──────────────┤
        ├────── registry reads programmes ─────────►│
        └──────────►  Master Data  ◄────────────────┘
              locations, code lists

 Mocks: ProGres v4 · URSB · NGO Bureau · UGPass
```

There are three Docker Compose projects on one network:

| Project | What | Where it is defined |
|---|---|---|
| `func-gate-rp` | OpenG2P platform: PostgreSQL, Keycloak, Master Data, approvals | `dev/ref-stack/…/docker-compose.gate.yaml` (OpenG2P's) |
| `refugee-registry` | Our registry, UI and mocks | `refugee-registry/docker-compose.yaml` |
| `refugee-pbms` | Our PBMS | `refugee-registry/docker-compose.pbms.yaml` |

## 8. Before you commit

- Run both test suites (section 3).
- Commit no real personal data, database dumps, `.env` files or keys.
- Do not commit `dev/` or `refs/`. They are ignored on purpose.
- Moving an OpenG2P version? Read [PINS.md](PINS.md). `setup.sh` holds the same
  commit hashes and must be changed with it.

## Read next

1. [HANDOVER.md](HANDOVER.md): what is done, what is not, the known traps
2. [DEMO_GUIDE.md](../refugee-registry/docs/DEMO_GUIDE.md): using the system
3. [kt/00-INDEX.md](kt/00-INDEX.md): how it works inside
