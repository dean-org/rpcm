"""The MOCK BIMS and the synthetic biometrics the MOCK scanner sends.

The scanner itself is MOSIP's MockMDS (Java, mocks/mock-mds), which cannot run
here. `mockmds_capture` below builds a capture exactly as MockMDS does in Auth
mode (SBIServiceResponse.getBiometricData + CryptoUtility.encrypt): the ISO
record AES-256-GCM-encrypted under a fresh key, that key RSA-OAEP-SHA256-
encrypted for BIMS's certificate, IV and AAD the last 12 and 16 bytes of
timestamp XOR transactionId, the whole signed RS256 by the device with its
certificate in x5c. The real MockMDS against the real BIMS and eSignet is
`./run.sh esignet-check` (MODALITY=Finger|Face|Iris).

The challenge is built as eSignet's login page (oidc-ui 1.8.0) builds it: the
scanner's `biometrics` list with each item's `error` removed, JSON, base64.
"""

import base64
import hashlib
import importlib
import json
import os
import struct
import sys
import zlib
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import padding, rsa
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.x509.oid import NameOID
from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parent.parent
MOCKS = ROOT.parent / "mocks"
DATA = MOCKS / "data"
sys.path.insert(0, str(MOCKS))

bims = importlib.import_module("refugee_mocks.bims")
samples = importlib.import_module("refugee_mocks.biometric_samples")

PROGRES = json.loads((DATA / "progres_individuals.json").read_text())["individuals"]
ACTIVE = next(i["progres_id"] for i in PROGRES if i["active"])
OTHER = next(i["progres_id"] for i in PROGRES if i["active"] and i["progres_id"] != ACTIVE)
INACTIVE = next(i["progres_id"] for i in PROGRES if not i["active"])
RP, CLIENT = "rpcms", "rpcms-pbms"
AUTH = f"/v1/mock-identity-system/v2/kyc-auth/{RP}/{CLIENT}"
EXCHANGE = f"/v1/mock-identity-system/v3/kyc-exchange/{RP}/{CLIENT}"
MODALITIES = ["Finger", "Face", "Iris"]


def b64u(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).decode().rstrip("=")


def _self_signed(cn: str):
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, cn)])
    now = datetime.now(timezone.utc)
    cert = (x509.CertificateBuilder().subject_name(name).issuer_name(name)
            .public_key(key.public_key()).serial_number(x509.random_serial_number())
            .not_valid_before(now - timedelta(days=1)).not_valid_after(now + timedelta(days=30))
            .sign(key, hashes.SHA256()))
    return key, cert


DEVICE_KEY, DEVICE_CERT = _self_signed("TEST DEVICE")


@pytest.fixture(scope="module")
def ids():
    return TestClient(bims.create_app())


@pytest.fixture(scope="module")
def bims_cert(ids):
    """What MockMDS does before every Auth capture: log in, fetch the certificate."""
    r = ids.post("/v1/authmanager/authenticate/clientidsecretkey", json={
        "id": "string", "metadata": {}, "version": "string", "requesttime": "now",
        "request": {"appId": "rpcms-mock-mds", "clientId": bims.MDS_CLIENT_ID,
                    "secretKey": bims.MDS_SECRET}})
    token = r.headers["authorization"]
    pem = ids.get("/idauthentication/v1/internal/getCertificate",
                  params={"applicationId": "IDA", "referenceId": "IDA-FIR"},
                  cookies={"Authorization": token}).json()["response"]["certificate"]
    return x509.load_pem_x509_certificate(pem.encode())


def mockmds_capture(cert, person, modality="Finger", *, purpose="Auth",
                    record=None, tamper=False, transaction="TXN-x_y-0001") -> dict:
    record = samples.iso_record(person, modality) if record is None else record
    timestamp = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%f")[:-3] + "Z"
    a, b = timestamp.encode(), transaction.encode()
    n = max(len(a), len(b))
    mix = bytes(p ^ q for p, q in zip(a.rjust(n, b"\0"), b.rjust(n, b"\0")))
    session = AESGCM.generate_key(bit_length=256)
    payload = {"bioType": modality, "bioSubType": None if modality == "Face" else "UNKNOWN",
               "purpose": purpose, "env": "Staging", "domainUri": "http://localhost:18110",
               "bioValue": b64u(AESGCM(session).encrypt(mix[-12:], record, mix[-16:])),
               "transactionId": transaction, "timestamp": timestamp,
               "requestedScore": "70.0", "qualityScore": "80.0"}
    head = b64u(json.dumps({"x5c": [base64.b64encode(DEVICE_CERT.public_bytes(
        serialization.Encoding.DER)).decode()], "alg": "RS256", "typ": "JWT"}).encode())
    body = b64u(json.dumps(payload).encode())
    sig = DEVICE_KEY.sign(f"{head}.{body}".encode(), padding.PKCS1v15(), hashes.SHA256())
    if tamper:
        sig = bytes([sig[0] ^ 1]) + sig[1:]
    oaep = padding.OAEP(mgf=padding.MGF1(hashes.SHA256()), algorithm=hashes.SHA256(), label=None)
    return {"specVersion": "0.9.5", "data": f"{head}.{body}.{b64u(sig)}",
            "hash": hashlib.sha256(record).hexdigest().upper(),
            "sessionKey": b64u(cert.public_key().encrypt(session, oaep)),
            "thumbprint": hashlib.sha256(cert.public_bytes(serialization.Encoding.DER))
                                 .hexdigest().upper()}


def challenge(*items) -> str:
    return base64.b64encode(json.dumps(list(items), separators=(",", ":")).encode()).decode()


def authenticate(ids, individual_id, biometrics):
    return ids.post(AUTH, json={"transactionId": "T1", "individualId": individual_id,
                                "biometrics": biometrics,
                                "claimMetadataRequired": False}).json()


def last_reason(ids):
    return ids.get("/__mock__/log").json()["decisions"][0]["why"]


# ------------------------------------------------------ synthetic biometrics
def test_the_records_never_change():
    """BIMS and the MockMDS image draw these separately: the bytes must be fixed.

    If this fails, the generator changed: rebuild BOTH the mocks image and the
    scanner (`./run.sh esignet` rebuilds them) and update these hashes.
    """
    got = {m: hashlib.sha256(samples.iso_record("UGA-00423318", m)).hexdigest()[:16]
           for m in MODALITIES}
    assert got == {"Finger": "5145e5bcec352977", "Face": "9e9f90328f758138",
                   "Iris": "00d027a05bf4709a"}


@pytest.mark.parametrize("modality,magic,version,header", [
    ("Finger", b"FIR\x00", b"020\x00", 16), ("Face", b"FAC\x00", b"030\x00", 17),
    ("Iris", b"IIR\x00", b"020\x00", 16)])
def test_each_record_is_iso_19794_2011_around_a_png_saying_it_is_synthetic(
        modality, magic, version, header):
    rec = samples.iso_record(ACTIVE, modality)
    assert rec[:4] == magic and rec[4:8] == version
    assert struct.unpack(">I", rec[8:12])[0] == len(rec)                 # record length
    assert struct.unpack(">I", rec[header:header + 4])[0] == len(rec) - header
    png = rec[rec.index(b"\x89PNG"):]
    assert struct.unpack(">I", rec[rec.index(b"\x89PNG") - 4:rec.index(b"\x89PNG")])[0] == len(png)
    assert samples.NOTICE in png
    width, height = struct.unpack(">II", png[16:24])
    idat = png.index(b"IDAT")
    raw = zlib.decompress(png[idat + 4:idat + 4 + struct.unpack(">I", png[idat - 4:idat])[0]])
    assert len(raw) == height * (width + 1)                               # 8-bit grey rows


def test_everyone_differs_and_the_same_person_is_always_the_same():
    people = [i["progres_id"] for i in PROGRES[:25]] + [samples.UNENROLLED]
    records = {(p, m): samples.iso_record(p, m) for p in people for m in MODALITIES}
    assert len({hashlib.sha256(r).digest() for r in records.values()}) == len(records)
    samples.iso_record.cache_clear()
    assert all(samples.iso_record(p, m) == r for (p, m), r in records.items())


def test_profiles_are_written_as_mockmds_reads_them(tmp_path):
    catalogue = tmp_path / "c.json"
    catalogue.write_text(json.dumps({"individuals": PROGRES[:3]}))
    assert samples.main(["x", str(tmp_path / "Profile"), str(catalogue)]) == 0
    dirs = sorted(p.name for p in (tmp_path / "Profile").iterdir())
    assert dirs == sorted(["Default"] + [i["progres_id"] for i in PROGRES[:3]])
    auth = tmp_path / "Profile" / ACTIVE / "Auth"
    assert sorted(p.name for p in auth.iterdir()) == ["Face.iso", "Left_Index.iso", "Left_Iris.iso"]
    assert (auth / "Face.iso").read_bytes() == samples.iso_record(ACTIVE, "Face")
    default = tmp_path / "Profile" / "Default" / "Auth" / "Left_Index.iso"
    assert default.read_bytes() == samples.iso_record(samples.UNENROLLED, "Finger")


# ------------------------------------------- what MockMDS calls before capture
def test_mockmds_must_log_in_with_its_own_credentials(ids):
    r = ids.post("/v1/authmanager/authenticate/clientidsecretkey", json={
        "request": {"appId": "x", "clientId": bims.MDS_CLIENT_ID, "secretKey": "wrong"}})
    assert r.status_code == 401 and "authorization" not in r.headers


def test_the_certificate_needs_the_log_in_token(ids):
    r = ids.get("/idauthentication/v1/internal/getCertificate", cookies={"Authorization": "nope"})
    assert r.status_code == 401


def test_the_certificate_is_bims_own(bims_cert):
    assert bims_cert.public_key().public_numbers() == bims.KEY.public_key().public_numbers()


# --------------------------------------------------------------- matching
@pytest.mark.parametrize("modality", MODALITIES)
def test_the_right_person_matches(ids, bims_cert, modality):
    r = authenticate(ids, ACTIVE, challenge(mockmds_capture(bims_cert, ACTIVE, modality)))
    assert r["response"]["authStatus"] is True, last_reason(ids)
    assert r["response"]["kycToken"] and r["response"]["partnerSpecificUserToken"]


@pytest.mark.parametrize("who", [OTHER, samples.UNENROLLED])
def test_the_wrong_person_does_not_match(ids, bims_cert, who):
    r = authenticate(ids, ACTIVE, challenge(mockmds_capture(bims_cert, who)))
    assert r["response"]["authStatus"] is False
    assert r["errors"][0]["errorCode"] == "auth_failed"
    assert last_reason(ids) == "no match"


def test_another_modality_of_the_right_person_is_not_a_finger(ids, bims_cert):
    face = samples.iso_record(ACTIVE, "Face")
    r = authenticate(ids, ACTIVE, challenge(mockmds_capture(bims_cert, ACTIVE, "Finger", record=face)))
    assert r["response"]["authStatus"] is False


def test_an_inactive_progres_record_fails_even_with_its_own_finger(ids, bims_cert):
    r = authenticate(ids, INACTIVE, challenge(mockmds_capture(bims_cert, INACTIVE)))
    assert r["response"]["authStatus"] is False
    # The caller is never told why; only the mock's own log says.
    assert r["errors"][0]["errorCode"] == "auth_failed"
    assert last_reason(ids).startswith("matched, but")


def test_an_id_nobody_enrolled_fails(ids, bims_cert):
    authenticate(ids, "UGA-99999999", challenge(mockmds_capture(bims_cert, ACTIVE)))
    assert last_reason(ids) == "not enrolled"


@pytest.mark.parametrize("change,reason", [
    ({"tamper": True}, "device signature does not verify"),
    ({"purpose": "Registration"}, "purpose 'Registration', not Auth"),
])
def test_a_capture_the_device_did_not_sign_for_auth_is_refused(ids, bims_cert, change, reason):
    r = authenticate(ids, ACTIVE, challenge(mockmds_capture(bims_cert, ACTIVE, **change)))
    assert r["response"]["authStatus"] is False
    assert last_reason(ids) == f"capture refused: {reason}"


def test_a_capture_encrypted_for_another_system_is_refused(ids):
    _, other_cert = _self_signed("SOMEONE ELSE")
    r = authenticate(ids, ACTIVE, challenge(mockmds_capture(other_cert, ACTIVE)))
    assert r["response"]["authStatus"] is False
    assert last_reason(ids) == "capture refused: encrypted for another certificate"


def test_a_capture_altered_in_transit_does_not_decrypt(ids, bims_cert):
    item = mockmds_capture(bims_cert, ACTIVE)
    item["sessionKey"] = mockmds_capture(bims_cert, ACTIVE)["sessionKey"]   # another capture's key
    r = authenticate(ids, ACTIVE, challenge(item))
    assert r["response"]["authStatus"] is False
    assert last_reason(ids).startswith("capture refused: does not decrypt")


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


def _login(ids, cert):
    return authenticate(ids, ACTIVE, challenge(mockmds_capture(cert, ACTIVE)))["response"]


def test_user_info_is_the_subject_the_reference_and_consented_id_only(ids, bims_cert):
    auth = _login(ids, bims_cert)
    r = _exchange(ids, auth["kycToken"], ["individual_id"])
    kyc = json.loads(base64.b64decode(r["response"]["kyc"]))
    assert set(kyc) == {"sub", "individual_id", "auth_reference"}
    assert kyc["individual_id"] == ACTIVE
    assert kyc["sub"] == auth["partnerSpecificUserToken"] != ACTIVE
    assert kyc["auth_reference"].startswith("BIMS-AUTH-")


def test_without_consent_the_progres_id_is_not_released(ids, bims_cert):
    auth = _login(ids, bims_cert)
    kyc = json.loads(base64.b64decode(_exchange(ids, auth["kycToken"], [])["response"]["kyc"]))
    assert "individual_id" not in kyc


def test_a_kyc_token_is_single_use_and_bound_to_its_id(ids, bims_cert):
    auth = _login(ids, bims_cert)
    assert _exchange(ids, auth["kycToken"], [], individual_id=OTHER)["errors"]
    auth = _login(ids, bims_cert)
    assert _exchange(ids, auth["kycToken"], [])["response"]
    assert _exchange(ids, auth["kycToken"], [])["errors"][0]["errorCode"] == "invalid_transaction"


def test_no_signing_keys_of_its_own(ids):
    """eSignet signs the user info; BIMS publishes no keys."""
    assert ids.get("/v1/mock-identity-system/keys.json").json()["response"] == {"allCertificates": []}


# ------------------------------------------------------- who is at the scanner
def test_bims_no_longer_chooses_who_is_at_the_scanner(ids):
    """The scanner's terminal asks (./run.sh scanner); BIMS has no page for it."""
    assert ids.get("/__mock__/scanner").status_code == 404
    assert ids.post("/__mock__/presenting", json={"person": ACTIVE}).status_code == 404
    assert not hasattr(bims, "set_presenting")


def test_the_scanner_asks_in_its_terminal_at_every_auth_capture():
    """RPCMS patch 3 is wired in: started from main(), asked per capture, and
    switched off without a terminal or with RPCMS_SCANNER_ASK=0."""
    src = MOCKS / "mock-mds" / "src" / "main" / "java" / "io" / "mosip" / "mock" / "sbi"
    main = (src / "test" / "TestMockSBI.java").read_text()
    assert "ScannerConsole.start();" in main
    capture = (src / "service" / "SBIServiceResponse.java").read_text()
    assert capture.count("ScannerConsole.whoIsAtTheScanner(bioType, endTime, mockService.getProfileId())") == 1
    console = (src / "rpcms" / "ScannerConsole.java").read_text()
    assert 'System.getenv("RPCMS_SCANNER_ASK")' in console and "System.console() == null" in console
    assert "SBIConstant.PROFILE_DEFAULT" in console        # Enter = someone nobody enrolled


def test_the_mockmds_config_points_at_this_bims_and_not_at_mosip():
    props = (MOCKS / "mock-mds" / "application.properties").read_text()
    conf = dict(line.split("=", 1) for line in props.splitlines()
                if "=" in line and not line.startswith("#"))
    assert conf["mosip.auth.server.url"].startswith("http://refugee-mock-bims:8000/")
    assert conf["mosip.ida.server.url"].startswith("http://refugee-mock-bims:8000/")
    assert conf["mosip.auth.clientid"] == bims.MDS_CLIENT_ID
    assert conf["mosip.auth.secretkey"] == bims.MDS_SECRET
    assert "mosip.net" not in props


def test_no_photographs_or_vendor_binaries_are_vendored():
    files = [p for p in (MOCKS / "mock-mds").rglob("*") if p.is_file()]
    assert not [p for p in files if p.suffix.lower() in {".jpg", ".jpeg", ".png", ".iso",
                                                         ".dll", ".lic", ".jar"}]
    assert os.path.getsize(MOCKS / "mock-mds" / "pom.xml") < 20000
