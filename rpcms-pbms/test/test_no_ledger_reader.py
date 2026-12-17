"""The registry's assistance ledger is retired (17 Dec 2026).

Double-dipping across partners cannot happen by design - one partner per zone,
households registered to the zone, one programme per benefit type at a time,
one ProGres ID per person - so nothing in PBMS reads the ledger or decides on
it any more. "Delivered" comes from PBMS's own distribution lines.
"""

from pathlib import Path

PBMS = Path(__file__).resolve().parent.parent
RETIRED = ("g2p_register_assistance_ledger", "CrossPartnerDuplicateRule",
           "DUPLICATE_ASSISTANCE_TYPE", "DUPLICATE_CYCLE_CODE")


def test_nothing_in_pbms_reads_the_retired_ledger():
    hits = []
    for root in (PBMS / "extensions", PBMS / "odoo"):
        for path in root.rglob("*"):
            if path.suffix not in {".py", ".xml", ".yaml", ".yml", ".env"} or not path.is_file():
                continue
            text = path.read_text(errors="ignore")
            hits += [f"{path.relative_to(PBMS)}: {word}" for word in RETIRED if word in text]
    assert not hits, "\n".join(hits)


def test_the_registry_compose_no_longer_configures_the_rule():
    compose = PBMS.parent / "refugee-registry" / "docker-compose.pbms.yaml"
    text = compose.read_text()
    assert "DUPLICATE_ASSISTANCE_TYPE" not in text and "DUPLICATE_CYCLE_CODE" not in text
