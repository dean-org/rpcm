"""reset-demo also clears ODK Central's survey submissions (21 Dec 2026).

Old test surveys stayed in Central after every reset and confused the next
demo. `setup_odk.py submissions [--yes]` lists them, or moves them to
Central's trash - what Central's own Delete does, restorable there - in every
project and form. The connector's checkpoint is left alone, so nothing old is
ever sent to the registry again.

FakeCentral answers the four Central API calls the script makes, from a dict.
"""

import importlib.util
from pathlib import Path
from urllib.parse import unquote

import pytest

SCRIPTS = Path(__file__).resolve().parents[2] / "scripts"


def _setup_odk():
    spec = importlib.util.spec_from_file_location("setup_odk", SCRIPTS / "setup_odk.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class FakeCentral:
    def __init__(self):
        self.projects = {
            1: ("RPCM PMT Demo", {"rpcms_pmt_poc": ["uuid:a", "uuid:b"]}),
            2: ("RPCMS Update RH", {"rpcms_pmt_poc_1": ["uuid:c"], "empty_form": []}),
        }
        self.trash = []

    def __call__(self, path, method="GET"):
        # Decoded per segment, as a web server does.
        parts = [unquote(p) for p in path.strip("/").split("/")]
        if parts == ["projects"] and method == "GET":
            return [{"id": pid, "name": name} for pid, (name, _) in self.projects.items()]
        if parts[0] == "projects" and parts[2:] == ["forms"] and method == "GET":
            return [{"xmlFormId": f} for f in self.projects[int(parts[1])][1]]
        if parts[2] == "forms" and parts[4:] == ["submissions"] and method == "GET":
            return [{"instanceId": i}
                    for i in self.projects[int(parts[1])][1][parts[3]]]
        if parts[2] == "forms" and parts[4] == "submissions" and method == "DELETE":
            submissions = self.projects[int(parts[1])][1][parts[3]]
            submissions.remove(parts[5])
            self.trash.append(parts[5])
            return {"success": True}
        raise AssertionError(f"unexpected Central call: {method} {path}")


def test_lists_every_submission_in_every_project_and_form():
    setup = _setup_odk()
    assert setup.clear_submissions(FakeCentral(), go=False) == [
        ("RPCM PMT Demo", "rpcms_pmt_poc", 2),
        ("RPCMS Update RH", "rpcms_pmt_poc_1", 1),
    ]


def test_a_dry_run_deletes_nothing():
    setup = _setup_odk()
    central = FakeCentral()
    setup.clear_submissions(central, go=False)
    assert central.trash == []


def test_yes_moves_every_submission_to_centrals_trash():
    setup = _setup_odk()
    central = FakeCentral()
    removed = setup.clear_submissions(central, go=True)
    assert sorted(central.trash) == ["uuid:a", "uuid:b", "uuid:c"]
    assert sum(n for *_, n in removed) == 3
    assert setup.clear_submissions(central, go=False) == []


def test_instance_ids_are_escaped_in_the_delete_path():
    """Central instance IDs carry a colon (uuid:...); a stray slash or space
    in one must not change which URL is called."""
    setup = _setup_odk()
    assert setup.submission_path(1, "rpcms_pmt_poc", "uuid:a/b c") == \
        "/projects/1/forms/rpcms_pmt_poc/submissions/uuid%3Aa%2Fb%20c"


@pytest.mark.parametrize("argv, go, skip", [
    ([], False, False),
    (["--yes"], True, False),
    (["-y"], True, False),
    (["--force"], True, False),
    (["--orphans"], False, True),
    (["--orphan", "--yes"], True, True),
])
def test_takes_the_same_flags_as_reset_demo(argv, go, skip):
    """run.sh passes reset-demo's own arguments through. --orphans touches
    only stale approval tasks, so it must leave ODK alone."""
    setup = _setup_odk()
    args = setup.parse_args(["submissions", *argv])
    assert (args.yes, args.orphans) == (go, skip)
