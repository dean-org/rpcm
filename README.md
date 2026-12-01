# RPCMS — Refugee Partnership Coordination & Monitoring System

RPCMS coordinates the NGO partners serving refugees in Uganda. It registers
partners and refugee households, decides who is eligible for a programme, records
the assistance assigned to each household, and stops the same household being
served twice.

It is built as extensions to two [OpenG2P](https://openg2p.org) products:

| Product | Version | What it does here |
|---|---|---|
| **Registry** | 1.2.2-rc.700 | Partners, households, members, the shared assistance ledger |
| **PBMS** (Odoo 17) | 4.0.0-rc.22 | Programmes, eligibility, cycles, entitlements |

## Get started

You need Docker, Git, Python 3 and about 30 GB of free disk.
**Full instructions: [docs/SETUP.md](docs/SETUP.md).**

```bash
git clone <this repository> rpcms && cd rpcms
./setup.sh                                        # checks your machine, fetches OpenG2P
echo '127.0.0.1 keycloak' | sudo tee -a /etc/hosts   # once, for browser login

cd refugee-registry
./run.sh              # start everything
./run.sh ui           # build the RPCMS screens (first time only)
./run.sh demo-seed    # load the fictional demo data
```

| Open | Address | Login |
|---|---|---|
| Registry | http://localhost:3000 | `admin` / `admin` |
| PBMS | http://localhost:18069/web | `admin` / `admin` |

## Rules this project must keep

1. **RPCMS records assistance. It never pays.** No disbursement list is approved.
2. **ProGres v4 is authentication only:** a Yes/No, a reference and a time. No
   refugee profile data is copied from it.
3. **Fictional data only.** Never commit or load real refugee, partner or permit data.
4. **Never run `docker volume prune`.** The databases live in Docker volumes and
   are not in Git.

## What is where

| Path | What |
|---|---|
| `refugee-registry/` | Registry extension, UI screens, mocks, compose files, `run.sh` |
| `rpcms-pbms/` | Our PBMS fork. The RPCMS addon is `odoo/g2p_refugee_programme/` |
| `patches/` | The one change RPCMS makes to the OpenG2P platform, applied by `setup.sh` |
| `docs/` | Documentation |
| `dev/`, `refs/` | OpenG2P sources fetched by `setup.sh`. Not in Git. `refs/` is read-only reference |

## Documentation

| Read | For |
|---|---|
| [docs/SETUP.md](docs/SETUP.md) | Installing, running, daily development, troubleshooting |
| [refugee-registry/docs/DEMO_GUIDE.md](refugee-registry/docs/DEMO_GUIDE.md) | Using and demonstrating the system, step by step |
| [docs/kt/00-INDEX.md](docs/kt/00-INDEX.md) | How it works inside, file by file |
| [docs/HANDOVER.md](docs/HANDOVER.md) | Project state, open questions, known traps |
| [docs/PINS.md](docs/PINS.md) | Every pinned version |

The ProGres v4, URSB, NGO Bureau and UGPass systems are **mocks**. The passwords
in the compose files are local demo values and must not be used in a deployment.
