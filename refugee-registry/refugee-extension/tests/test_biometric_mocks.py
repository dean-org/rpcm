"""The mock scanner (SBI) and the mock BIMS, end to end, without eSignet.

The challenge is built exactly as eSignet's login page (oidc-ui 1.8.0,
L1Biometrics.js) builds it: the scanner's `biometrics` list with each item's
`error` removed, JSON-encoded, then base64. That string is what eSignet's mock
plugin forwards to BIMS as `biometrics`.
"""

import base64
import importlib
import json
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parent.parent
MOCKS = ROOT.parent / "mocks"
DATA = MOCKS / "data"
sys.path.insert(0, str(MOCKS))
sys.path.insert(0, str(ROOT.parent / "scripts"))

bims = importlib.import_module("refugee_mocks.bims")
sbi = importlib.import_module("refugee_mocks.sbi")
make = importlib.import_module("make_mock_biometrics")

PROGRES = json.loads((DATA / "progres_individuals.json").read_text())["individuals"]
ENROLMENTS = json.loads((DATA / "bims_biometrics.json").read_text())["enrolments"]
ACTIVE = next(i["progres_id"] for i in PROGRES if i["active"])
OTHER = next(i["progres_id"] for i in PROGRES if i["active"] and i["progres_id"] != ACTIVE)
INACTIVE = next(i["progres_id"] for i in PROGRES if not i["active"])
RP, CLIENT = "rpcms", "rpcms-pbms"
AUTH = f"/v1/mock-identity-system/v2/kyc-auth/{RP}/{CLIENT}"
EXCHANGE = f"/v1/mock-identity-system/v3/kyc-exchange/{RP}/{CLIENT}"


@pytest.fixture(scope="module")
def scanner():
    return TestClient(sbi.create_app())


@pytest.fixture(scope="module")
def ids():
    return TestClient(bims.create_app())


def challenge(scanner, person, modality="Finger"):
    scanner.post("/presenting", json={"person": person})
    device = "1" if modality == "Finger" else "2"
    r = scanner.request("CAPTURE", "/capture", json={
        "env": "Developer", "purpose": "Auth", "specVersion": "0.9.5",
        "transactionId": "TXN1", "bio": [{"type": modality, "deviceId": device}]})
    assert r.status_code == 200
    items = r.json()["biometrics"]
    assert items[0]["error"]["errorCode"] == "0"
    for item in items:
        del item["error"]
    return base64.b64encode(json.dumps(items, separators=(",", ":")).encode()).decode()


def authenticate(ids, individual_id, biometrics):
    return ids.post(AUTH, json={"transactionId": "T1", "individualId": individual_id,
                                "biometrics": biometrics,
                                "claimMetadataRequired": False}).json()


# ----------------------------------------------------------- the data files
def test_every_progres_individual_is_enrolled_once():
    assert sorted(e["progres_id"] for e in ENROLMENTS) == sorted(i["progres_id"] for i in PROGRES)


def test_the_enrolment_file_is_what_the_generator_writes():
    for e in ENROLMENTS:
        assert e["finger"] == make.template(e["progres_id"], "Finger")
        assert e["face"] == make.template(e["progres_id"], "Face")


def test_the_enrolment_file_holds_no_profile_data():
    assert all(set(e) == {"progres_id", "finger", "face"} for e in ENROLMENTS)


# ------------------------------------------------------------- the scanner
def test_device_info_is_what_esignets_page_accepts(scanner):
    """The page keeps only devices certified L1 for purpose Auth."""
    infos = scanner.request("MOSIPDINFO", "/info").json()
    kinds = set()
    for item in infos:
        payload = bims._jwt_payload(item["deviceInfo"])
        assert payload["certification"] == "L1" and payload["purpose"] == "Auth"
        assert payload["deviceStatus"] == "Ready"
        kinds.add(bims._jwt_payload(payload["digitalId"])["type"])
    assert kinds == {"Finger", "Face"}


def test_custom_verbs_pass_the_browser_preflight(scanner):
    r = scanner.options("/capture", headers={
        "Origin": "http://localhost:18110", "Access-Control-Request-Method": "CAPTURE",
        "Access-Control-Request-Headers": "content-type"})
    assert r.status_code == 200
    # Named, not "*": Starlette's "*" leaves the custom verbs out.
    assert "CAPTURE" in r.headers["access-control-allow-methods"]


def test_a_second_capture_is_close_to_but_not_the_enrolment():
    enrolled = sbi.TEMPLATES[ACTIVE]["Finger"]
    a, b = sbi.sample(ACTIVE, "Finger"), sbi.sample(ACTIVE, "Finger")
    assert a != enrolled and a != b
    assert bims.score(a, enrolled) >= bims.THRESHOLD


def test_an_unknown_id_on_the_control_page_falls_back_to_unknown(scanner):
    assert scanner.post("/presenting", json={"person": "UGA-99999999"}).json()["presenting"] == "unknown"


# ------------------------------------------------------------------- BIMS
@pytest.mark.parametrize("modality", ["Finger", "Face"])
def test_the_right_person_matches(scanner, ids, modality):
    r = authenticate(ids, ACTIVE, challenge(scanner, ACTIVE, modality))
    assert r["response"]["authStatus"] is True
    assert r["response"]["kycToken"] and r["response"]["partnerSpecificUserToken"]


@pytest.mark.parametrize("who", ["someone else", "unknown"])
def test_the_wrong_person_does_not_match(scanner, ids, who):
    person = OTHER if who == "someone else" else "unknown"
    r = authenticate(ids, ACTIVE, challenge(scanner, person))
    assert r["response"]["authStatus"] is False
    assert r["errors"][0]["errorCode"] == "auth_failed"


def test_an_inactive_progres_record_fails_even_with_its_own_finger(scanner, ids):
    r = authenticate(ids, INACTIVE, challenge(scanner, INACTIVE))
    assert r["response"]["authStatus"] is False
    # The caller is never told why; only the mock's own log says.
    assert r["errors"][0]["errorCode"] == "auth_failed"
    assert ids.get("/__mock__/log").json()["decisions"][0]["why"].startswith("matched, but")


def test_otp_pin_and_password_are_refused(ids):
    r = ids.post(AUTH, json={"transactionId": "T", "individualId": ACTIVE, "otp": "111111"}).json()
    assert r["errors"][0]["errorCode"] == "auth_factor_not_supported"


def test_a_garbage_capture_fails_cleanly(ids):
    r = authenticate(ids, ACTIVE, base64.b64encode(b"not json").decode())
    assert r["response"]["authStatus"] is False


# -------------------------------------------------------------- user info
def _exchange(ids, token, claims, individual_id=ACTIVE):
    return ids.post(EXCHANGE, json={"transactionId": "T1", "kycToken": token,
                                    "individualId": individual_id,
                                    "acceptedClaims": claims, "respType": "JWS"}).json()


def test_user_info_is_the_subject_the_reference_and_consented_id_only(scanner, ids):
    auth = authenticate(ids, ACTIVE, challenge(scanner, ACTIVE))["response"]
    r = _exchange(ids, auth["kycToken"], ["individual_id"])
    kyc = json.loads(base64.b64decode(r["response"]["kyc"]))
    assert set(kyc) == {"sub", "individual_id", "auth_reference"}
    assert kyc["individual_id"] == ACTIVE
    assert kyc["sub"] == auth["partnerSpecificUserToken"] != ACTIVE
    assert kyc["auth_reference"].startswith("BIMS-AUTH-")


def test_without_consent_the_progres_id_is_not_released(scanner, ids):
    auth = authenticate(ids, ACTIVE, challenge(scanner, ACTIVE))["response"]
    kyc = json.loads(base64.b64decode(_exchange(ids, auth["kycToken"], [])["response"]["kyc"]))
    assert "individual_id" not in kyc


def test_a_kyc_token_is_single_use_and_bound_to_its_id(scanner, ids):
    auth = authenticate(ids, ACTIVE, challenge(scanner, ACTIVE))["response"]
    assert _exchange(ids, auth["kycToken"], [], individual_id=OTHER)["errors"]
    auth = authenticate(ids, ACTIVE, challenge(scanner, ACTIVE))["response"]
    assert _exchange(ids, auth["kycToken"], [])["response"]
    assert _exchange(ids, auth["kycToken"], [])["errors"][0]["errorCode"] == "invalid_transaction"


def test_no_signing_keys_of_its_own(ids):
    """eSignet signs the user info; BIMS publishes no keys."""
    assert ids.get("/v1/mock-identity-system/keys.json").json()["response"] == {"allCertificates": []}
