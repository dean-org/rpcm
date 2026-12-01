"""Guard: the openg2p-registry pin must be identical everywhere it appears.

RPCMS extends ONE registry-platform version, used two ways:
  * the Docker base images — `ARG RP_VERSION=<v>` in every docker/*/Dockerfile
  * the Helm chart — the `openg2p-registry` dependency `version:` in Chart.yaml

If these drift, the images are built FROM one platform base while the chart
deploys a different platform's templates. `scripts/bump-rp-version.sh` moves
them together; this test fails the build if anything ever splits them.

Modelled on farmer-registry/test/test_rp_pin_lockstep.py and
pbms-connectors/test/test_pbms_pin_lockstep.py.
"""

import pathlib
import re

import pytest

REPO = pathlib.Path(__file__).resolve().parent.parent
CHART = REPO / "helm" / "openg2p-refugee-registry" / "Chart.yaml"

# A placeholder that is never published. Builds must fail on it.
FORBIDDEN_PREFIXES = ("0.0.0-develop",)


def _docker_pins() -> dict[str, str]:
    pins = {}
    for f in sorted((REPO / "docker").glob("*/Dockerfile")):
        m = re.search(r"^ARG RP_VERSION=(\S+)", f.read_text(), re.M)
        if m:
            pins[f.relative_to(REPO).as_posix()] = m.group(1)
    return pins


def _chart_pin() -> str | None:
    m = re.search(
        r"-\s*name:\s*openg2p-registry\b.*?version:\s*(\S+)",
        CHART.read_text(),
        re.S,
    )
    return m.group(1) if m else None


def test_every_dockerfile_declares_a_pin():
    pins = _docker_pins()
    assert pins, "no docker/*/Dockerfile declares ARG RP_VERSION"
    dockerfiles = sorted(p.relative_to(REPO).as_posix() for p in (REPO / "docker").glob("*/Dockerfile"))
    assert sorted(pins) == dockerfiles, (
        f"Dockerfiles without an ARG RP_VERSION pin: {set(dockerfiles) - set(pins)}"
    )


def test_chart_declares_a_pin():
    assert _chart_pin() is not None, f"no openg2p-registry dependency version in {CHART}"


def test_docker_and_chart_pins_are_identical():
    pins = _docker_pins()
    chart = _chart_pin()
    distinct = set(pins.values()) | {chart}
    assert len(distinct) == 1, (
        "openg2p-registry pin has drifted.\n"
        + "\n".join(f"  {k}: {v}" for k, v in sorted(pins.items()))
        + f"\n  {CHART.relative_to(REPO).as_posix()}: {chart}"
    )


@pytest.mark.parametrize("prefix", FORBIDDEN_PREFIXES)
def test_pin_is_not_an_unpublished_placeholder(prefix):
    pins = set(_docker_pins().values()) | {_chart_pin()}
    offenders = [p for p in pins if p and p.startswith(prefix)]
    assert not offenders, (
        f"{offenders} is an unpublished placeholder. Pin an exact published "
        f"version (see docs/PINS.md)."
    )


def test_extension_readme_exists():
    """hatchling fails the image build with `OSError: Readme file does not
    exist` if pyproject declares a readme that is not beside it. That error is
    hidden by `docker build -q`, so assert it here instead."""
    import tomllib
    pyproject = REPO / "refugee-extension" / "pyproject.toml"
    declared = tomllib.loads(pyproject.read_text())["project"].get("readme")
    assert declared, "pyproject declares no readme"
    assert (pyproject.parent / declared).is_file(), (
        f"refugee-extension/{declared} is missing; the Docker build will fail"
    )
