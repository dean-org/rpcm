#!/usr/bin/env python3
"""Smoke test: one biometric login through the REAL eSignet, with no browser.

Does what an officer's browser does on eSignet's login page, step by step,
through eSignet's own API (the calls oidc-ui 1.8.0 makes):

    oauth-details -> SBI capture -> authenticate (BIO) -> auth-code
    -> token (private_key_jwt + PKCE) -> userinfo

and checks the id_token and the user info against eSignet's published keys.
It registers its OWN throwaway client, so it never touches PBMS's. The capture
comes from the MOCK scanner (MOSIP MockMDS) with the very request eSignet's
page sends, eSignet's transaction ID included; MockMDS encrypts it for BIMS.
`./run.sh esignet-check` gives it a private scanner that asks nothing (no
terminal); who is at it is set with MockMDS's admin API.

    ./run.sh esignet-check                     # the right person: must succeed
    ./run.sh esignet-check UGA-00402277        # inactive in ProGres: must fail
    ./run.sh esignet-check UGA-00423318 unknown   # someone else at the scanner
    MODALITY=Face ./run.sh esignet-check       # Finger (default), Face or Iris

Runs inside the mocks image on eSignet's network (stdlib + cryptography only).
Exit 0 = the outcome was the expected one.
"""

import base64
import hashlib
import http.cookiejar
import json
import os
import secrets
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone

from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import padding, rsa

UI = os.environ.get("ESIGNET_INTERNAL", "http://refugee-esignet-ui:3000")
PUBLIC = os.environ.get("ESIGNET_PUBLIC", "http://localhost:18110")
SBI = os.environ.get("SBI_URL", "http://rpcmstest-scanner-check:4501")
BIMS = os.environ.get("BIMS_URL", "http://refugee-mock-bims:8000")
MODALITY = os.environ.get("MODALITY", "Finger")
API = UI + "/v1/esignet"
REDIRECT = "http://localhost:18069/g2p_beneficiary_auth/callback"

jar = http.cookiejar.CookieJar()
opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(jar))


def b64u(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).decode().rstrip("=")


def b64u_dec(s: str) -> bytes:
    return base64.urlsafe_b64decode(s + "=" * (-len(s) % 4))


def now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%f")[:-3] + "Z"


def call(method, url, body=None, headers=None, form=False):
    data = None
    hdrs = dict(headers or {})
    if body is not None:
        if form:
            data = urllib.parse.urlencode(body).encode()
            hdrs["Content-Type"] = "application/x-www-form-urlencoded"
        else:
            data = json.dumps(body).encode()
            hdrs["Content-Type"] = "application/json"
    req = urllib.request.Request(url, data=data, headers=hdrs, method=method)
    try:
        with opener.open(req, timeout=30) as r:
            raw = r.read().decode()
    except urllib.error.HTTPError as e:
        raw = e.read().decode()
        if e.code >= 500 or not raw:
            raise SystemExit(f"{method} {url}: HTTP {e.code} {raw[:300]}")
    try:
        return json.loads(raw)
    except ValueError:
        return raw


def csrf() -> dict:
    # Spring Security 6 wants the MASKED token from the body, with the cookie
    # this same call sets; the raw cookie value is refused (403).
    r = call("GET", API + "/csrf/token")
    return {r["headerName"]: r["token"]}


def sign_rs256(key, claims: dict, kid: str) -> str:
    head = b64u(json.dumps({"alg": "RS256", "typ": "JWT", "kid": kid}).encode())
    body = b64u(json.dumps(claims).encode())
    sig = key.sign(f"{head}.{body}".encode(), padding.PKCS1v15(), hashes.SHA256())
    return f"{head}.{body}.{b64u(sig)}"


def verify_jwt(token: str, jwks: dict) -> dict:
    head_b, body_b, sig_b = token.split(".")
    head = json.loads(b64u_dec(head_b))
    for k in jwks["keys"]:
        if k.get("kid") != head.get("kid"):
            continue
        pub = rsa.RSAPublicNumbers(int.from_bytes(b64u_dec(k["e"]), "big"),
                                   int.from_bytes(b64u_dec(k["n"]), "big")).public_key()
        # eSignet 1.8 signs with PS256 (RSA-PSS); accept RS256 as well.
        pad = padding.PSS(mgf=padding.MGF1(hashes.SHA256()), salt_length=32) \
            if head.get("alg") == "PS256" else padding.PKCS1v15()
        pub.verify(b64u_dec(sig_b), f"{head_b}.{body_b}".encode(), pad, hashes.SHA256())
        return json.loads(b64u_dec(body_b))
    raise SystemExit(f"no JWKS key with kid {head.get('kid')}")


def main() -> int:
    person = sys.argv[1] if len(sys.argv) > 1 else "UGA-00423318"
    presenting = sys.argv[2] if len(sys.argv) > 2 else person
    expect_ok = os.environ.get("EXPECT", "auto")

    # 1. a throwaway client with its own key
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    nums = key.public_key().public_numbers()
    kid = secrets.token_hex(8)
    jwk = {"kty": "RSA", "e": b64u(nums.e.to_bytes(3, "big")),
           "n": b64u(nums.n.to_bytes(256, "big")), "kid": kid, "alg": "RS256", "use": "sig"}
    client_id = "rpcms-smoke-" + secrets.token_hex(4)
    r = call("POST", API + "/client-mgmt/client", {"requestTime": now_iso(), "request": {
        "clientId": client_id, "clientName": "RPCMS smoke test", "publicKey": jwk,
        "relyingPartyId": "rpcms", "userClaims": ["individual_id"],
        "authContextRefs": ["mosip:idp:acr:biometrics"],
        "logoUri": "http://localhost:18069/web/static/img/logo.png",
        "redirectUris": [REDIRECT], "grantTypes": ["authorization_code"],
        "clientAuthMethods": ["private_key_jwt"],
        "additionalConfig": {"userinfo_response_type": "JWS", "purpose": {"type": "verify"},
                             "signup_banner_required": False,
                             "forgot_pwd_link_required": False,
                             "consent_expire_in_mins": 60}}}, csrf())
    if r.get("errors"):
        raise SystemExit(f"client registration: {r['errors']}")
    print(f"  client {client_id} registered")

    # 2. what /authorize does in the browser
    verifier = b64u(secrets.token_bytes(32))
    challenge = b64u(hashlib.sha256(verifier.encode()).digest())
    nonce, state = secrets.token_urlsafe(12), secrets.token_urlsafe(12)
    r = call("POST", API + "/authorization/v2/oauth-details", {"requestTime": now_iso(), "request": {
        "clientId": client_id, "scope": "openid", "responseType": "code",
        "redirectUri": REDIRECT, "display": "page", "prompt": "consent",
        "acrValues": "mosip:idp:acr:biometrics", "nonce": nonce, "state": state,
        "claimsLocales": "en", "codeChallenge": challenge, "codeChallengeMethod": "S256",
        "claims": {"userinfo": {"individual_id": {"essential": True}}, "id_token": {}}}}, csrf())
    if not isinstance(r, dict) or r.get("errors") or not r.get("response"):
        raise SystemExit(f"oauth-details: {r}")
    details = r["response"]
    txn = details["transactionId"]
    dhash = b64u(hashlib.sha256(json.dumps(details, separators=(",", ":"),
                                           ensure_ascii=False).encode()).digest())
    hdr = {**csrf(), "oauth-details-key": txn, "oauth-details-hash": dhash}
    print(f"  eSignet transaction {txn[:12]}…, offers {details.get('authFactors')}")

    # 3. the scanner: who stands at it, which device, then the capture exactly
    #    as oidc-ui 1.8.0 (sbiService.capture_Auth) asks for it
    enrolled = {e["progres_id"] for e in call("GET", BIMS + "/__mock__/enrolments")["enrolled"]}
    profile = presenting if presenting in enrolled else "Default"   # Default: nobody enrolled
    r = call("POST", SBI + "/admin/profile", {"profileId": profile, "type": "Biometric Device"})
    if str(r.get("errorCode")) != "0":
        raise SystemExit(f"the scanner refused profile {profile}: {r}")
    print(f"  at the scanner: {presenting if profile != 'Default' else 'someone not enrolled'}")
    device = None
    for item in call("MOSIPDINFO", SBI + "/info"):
        info = json.loads(b64u_dec(item["deviceInfo"].split(".")[1]))
        kind = json.loads(b64u_dec(info["digitalId"].split(".")[1]))["type"]
        if kind == MODALITY and info.get("purpose") == "Auth":
            device = info
    if not device:
        raise SystemExit(f"the scanner offers no {MODALITY} device for Auth")
    cap = call("CAPTURE", SBI + "/capture", {
        "env": "Staging", "purpose": "Auth", "specVersion": device["specVersion"][0],
        "timeout": 30000, "captureTime": now_iso(), "domainUri": PUBLIC,
        "transactionId": txn,
        "bio": [{"type": MODALITY, "count": "1",
                 "bioSubType": None if MODALITY == "Face" else ["UNKNOWN"],
                 "requestedScore": "70", "deviceId": device["deviceId"],
                 "deviceSubId": 0, "previousHash": ""}],
        "customOpts": None})
    items = cap["biometrics"]
    err = items[0].get("error") or {}
    if str(err.get("errorCode")) != "0":
        raise SystemExit(f"scanner: error {err.get('errorCode')} {err.get('errorInfo')}")
    print(f"  {MODALITY} captured (device {device['deviceId']}), "
          f"encrypted for {items[0]['thumbprint'][:12]}…")
    for it in items:
        it.pop("error", None)
    bio = base64.b64encode(json.dumps(items, separators=(",", ":")).encode()).decode()

    # 4. authenticate, as L1Biometrics.js does
    r = call("POST", API + "/authorization/v3/authenticate", {"requestTime": now_iso(), "request": {
        "transactionId": txn, "individualId": person,
        "challengeList": [{"authFactorType": "BIO", "challenge": bio, "format": "encoded-json"}]}},
        hdr)
    ok = not r.get("errors")
    print(f"  authenticate {person} (scanner: {presenting}): "
          f"{'OK' if ok else r['errors'][0].get('errorCode')}")
    want = (person == presenting) if expect_ok == "auto" else expect_ok == "yes"
    if not ok:
        return 0 if not want else 1

    # 5. consent + auth code
    r = call("POST", API + "/authorization/auth-code", {"requestTime": now_iso(), "request": {
        "transactionId": txn, "acceptedClaims": ["individual_id"],
        "permittedAuthorizeScopes": []}}, hdr)
    if r.get("errors"):
        raise SystemExit(f"auth-code: {r['errors']}")
    redirect = r["response"]["redirectUri"] if "redirectUri" in r["response"] else None
    code = r["response"].get("code")
    assert r["response"].get("state") == state, r
    print(f"  auth code issued for {redirect or REDIRECT}")

    # 6. token, server to server (aud = the PUBLIC token endpoint)
    token_ep = PUBLIC + "/v1/esignet/oauth/v2/token"
    assertion = sign_rs256(key, {"iss": client_id, "sub": client_id, "aud": token_ep,
                                 "jti": secrets.token_hex(8), "iat": int(time.time()),
                                 "exp": int(time.time()) + 120}, kid)
    tok = call("POST", API + "/oauth/v2/token", {
        "grant_type": "authorization_code", "code": code, "redirect_uri": REDIRECT,
        "client_id": client_id, "code_verifier": verifier,
        "client_assertion_type": "urn:ietf:params:oauth:client-assertion-type:jwt-bearer",
        "client_assertion": assertion}, form=True)
    if "id_token" not in tok:
        raise SystemExit(f"token: {tok}")
    jwks = call("GET", UI + "/.well-known/jwks.json")
    idt = verify_jwt(tok["id_token"], jwks)
    assert idt["nonce"] == nonce and idt["aud"] == client_id and idt["iss"] == PUBLIC, idt
    ui = call("GET", API + "/oidc/userinfo", headers={"Authorization": "Bearer " + tok["access_token"]})
    info = verify_jwt(ui, jwks)
    print(f"  id_token: iss={idt['iss']} acr={idt.get('acr')} sub={idt['sub'][:12]}…")
    print(f"  userinfo: {json.dumps({k: v for k, v in info.items() if k not in ('iss', 'aud', 'iat', 'exp')})}")
    assert info.get("individual_id") == person, info
    return 0 if want else 1


if __name__ == "__main__":
    sys.exit(main())
