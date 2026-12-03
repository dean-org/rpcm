"""MOCK biometric scanner — a MOSIP SBI 0.9.5 device service.

=====================================================================
  THIS IS A MOCK. There is no scanner. It reads no finger and no face.
=====================================================================

eSignet's login page does not talk to a scanner directly. It looks for a
"Secure Biometric Interface" (SBI) device service on the officer's own machine,
http://127.0.0.1:4501-4600, and speaks three HTTP verbs to it:

    MOSIPDISC  /device   is a biometric device here?
    MOSIPDINFO /info     what is it (fingerprint / face, certified L1)?
    CAPTURE    /capture  capture one sample for this login

This service answers them as a fingerprint scanner and a face camera. Since
there is no real person in front of it, the demo operator chooses who is
"presenting" on its control page:

    http://127.0.0.1:4501/            pick a ProGres ID, or an unknown person

and the capture is that person's FICTIONAL enrolled template (from
data/bims_biometrics.json) with about 4% of its bytes changed, as a real
second capture never equals the first. The mock BIMS then matches it.

RUN IT WITH `uvicorn --http h11`. Uvicorn's default parser (httptools) refuses
any verb it does not know, so MOSIPDISC / MOSIPDINFO / CAPTURE never reach this
code (docker-compose.esignet.yaml sets it).

NOT DONE, ON PURPOSE: a real SBI signs its responses with a device key and
encrypts each biometric with a session key under the identity system's
certificate. Here the JWT signatures are a fixed mock key and nothing is
encrypted. Never point a real identity system at this.
"""

import base64
import hashlib
import hmac
import html
import json
import os
import random
import threading
from datetime import datetime, timezone

from urllib.parse import parse_qs

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse

from .seed import PROGRES_CATALOGUE, _load

PORT = int(os.environ.get("SBI_PORT", "4501"))
NOISE = float(os.environ.get("SBI_NOISE", "0.04"))
SPEC = "0.9.5"
_KEY = b"RPCMS-MOCK-SBI-NOT-A-DEVICE-KEY"

_FILE = _load("bims_biometrics.json") or {"enrolments": [], "template_bytes": 64}
TEMPLATES = {
    e["progres_id"]: {"Finger": base64.b64decode(e["finger"]),
                      "Face": base64.b64decode(e["face"])}
    for e in _FILE["enrolments"]
}
TEMPLATE_BYTES = int(_FILE.get("template_bytes", 64))
NOTES = {i["progres_id"]: i.get("_note", "") for i in PROGRES_CATALOGUE}
UNKNOWN = "unknown"

# Who is in front of the scanner right now. One operator, one desk.
_presenting = {"id": UNKNOWN}
_lock = threading.Lock()

DEVICES = {
    "1": {"type": "Finger", "subType": "Single", "model": "MOCK-FP-1", "serial": "MOCKFP0001"},
    "2": {"type": "Face", "subType": "Full face", "model": "MOCK-CAM-1", "serial": "MOCKCAM0001"},
}


def _b64u(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).decode().rstrip("=")


def _jwt(payload: dict) -> str:
    head = _b64u(json.dumps({"alg": "HS256", "typ": "JWT"}).encode())
    body = _b64u(json.dumps(payload).encode())
    sig = _b64u(hmac.new(_KEY, f"{head}.{body}".encode(), hashlib.sha256).digest())
    return f"{head}.{body}.{sig}"


def _now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%f")[:-3] + "Z"


def _digital_id(dev: dict) -> str:
    return _jwt({"serialNo": dev["serial"], "make": "RPCMS-MOCK", "model": dev["model"],
                 "type": dev["type"], "deviceSubType": dev["subType"],
                 "deviceProvider": "MOCK", "deviceProviderId": "MOCK", "dateTime": _now()})


def _device_info(device_id: str) -> dict:
    dev = DEVICES[device_id]
    return {"specVersion": [SPEC], "env": "Developer", "digitalId": _digital_id(dev),
            "deviceId": device_id, "deviceCode": dev["serial"], "purpose": "Auth",
            "serviceVersion": SPEC, "deviceStatus": "Ready", "firmware": "MOCK",
            "certification": "L1", "deviceSubId": ["0"],
            "callbackId": f"http://127.0.0.1:{PORT}/"}


def presenting() -> str:
    with _lock:
        return _presenting["id"]


def sample(person: str, modality: str) -> bytes:
    """One capture of `person`: their template with NOISE of the bytes changed."""
    enrolled = TEMPLATES.get(person, {}).get(modality)
    if enrolled is None:
        return os.urandom(TEMPLATE_BYTES)
    out = bytearray(enrolled)
    rng = random.SystemRandom()
    for i in rng.sample(range(len(out)), max(1, round(NOISE * len(out)))):
        out[i] = (out[i] + rng.randrange(1, 256)) % 256
    return bytes(out)


def capture_response(body: dict) -> dict:
    bio = (body.get("bio") or [{}])[0]
    dev = DEVICES.get(str(bio.get("deviceId") or "1"), DEVICES["1"])
    modality = bio.get("type") or dev["type"]
    person = presenting()
    data = {"digitalId": _digital_id(dev), "bioType": modality,
            "bioSubType": "UNKNOWN" if modality == "Finger" else "",
            "purpose": "Auth", "env": body.get("env") or "Developer",
            "domainUri": body.get("domainUri") or "",
            "bioValue": _b64u(sample(person, modality)),
            "transactionId": body.get("transactionId") or "",
            "timestamp": _now(), "requestedScore": bio.get("requestedScore") or "70",
            "qualityScore": "90"}
    token = _jwt(data)
    return {"biometrics": [{
        "specVersion": SPEC, "data": token,
        "hash": hashlib.sha256(token.encode()).hexdigest().upper(),
        "sessionKey": "", "thumbprint": "",
        "error": {"errorCode": "0", "errorInfo": "Success"},
    }]}


PAGE = """<!doctype html><html><head><meta charset="utf-8">
<title>MOCK scanner</title><style>
body{{font-family:system-ui,sans-serif;max-width:46rem;margin:2rem auto;padding:0 1rem;color:#222}}
.warn{{background:#fff3cd;border:1px solid #e0c36a;padding:.6rem .8rem;border-radius:6px}}
.now{{font-size:1.3rem;margin:1rem 0}} select,button{{font-size:1rem;padding:.4rem}}
small{{color:#666}}</style></head><body>
<div class="warn"><b>MOCK biometric scanner.</b> No finger or face is read. Choose who is
standing at the desk; eSignet's "Scan and verify" then sends that person's FICTIONAL
template. All IDs and templates are invented.</div>
<p class="now">At the scanner now: <b>{current}</b></p>
<form method="post" action="/presenting">
<select name="person">{options}</select> <button>Put at the scanner</button></form>
<p><small>Devices offered to eSignet: a fingerprint scanner and a face camera, both on
http://127.0.0.1:{port}. "Unknown person" is someone not enrolled in BIMS: the match fails.
Inactive ProGres records also fail. Set it from a script with
<code>POST /presenting</code> (form field <code>person</code>).</small></p>
</body></html>"""


def create_app() -> FastAPI:
    app = FastAPI(title="MOCK — biometric scanner (MOSIP SBI 0.9.5 device service)",
                  description=__doc__, version="0.1.0-mock")
    # eSignet's login page calls this from another origin with custom HTTP
    # verbs, so every one of them is preflighted. They must be NAMED: Starlette
    # expands allow_methods=["*"] to the standard verbs only, and the browser
    # then refuses CAPTURE.
    app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_headers=["*"],
                       allow_methods=["GET", "POST", "OPTIONS", "MOSIPDISC",
                                      "MOSIPDINFO", "CAPTURE", "RCAPTURE", "STREAM"])

    @app.api_route("/device", methods=["MOSIPDISC"])
    async def discover():
        return [{"deviceId": k, "deviceStatus": "Ready", "certification": "L1",
                 "serviceVersion": SPEC, "deviceSubId": ["0"],
                 "callbackId": f"http://127.0.0.1:{PORT}/", "digitalId": _digital_id(v),
                 "deviceCode": v["serial"], "specVersion": [SPEC], "purpose": "Auth",
                 "error": {"errorCode": "0", "errorInfo": "Success"}}
                for k, v in DEVICES.items()]

    @app.api_route("/info", methods=["MOSIPDINFO"])
    async def info():
        return [{"deviceInfo": _jwt(_device_info(k)),
                 "error": {"errorCode": "0", "errorInfo": "Success"}} for k in DEVICES]

    @app.api_route("/capture", methods=["CAPTURE"])
    async def capture(request: Request):
        try:
            body = await request.json()
        except Exception:
            body = {}
        return JSONResponse(capture_response(body))

    @app.get("/", response_class=HTMLResponse)
    async def page():
        current = presenting()
        opts = [(UNKNOWN, "Unknown person (not enrolled in BIMS)")] + [
            (pid, f"{pid} — {NOTES.get(pid, '')[:60]}") for pid in TEMPLATES]
        options = "".join(
            f'<option value="{html.escape(v)}"{" selected" if v == current else ""}>'
            f"{html.escape(t)}</option>" for v, t in opts)
        label = "an unknown person" if current == UNKNOWN else current
        return PAGE.format(current=html.escape(label), options=options, port=PORT)

    @app.post("/presenting")
    async def set_presenting(request: Request):
        # Form or JSON. Parsed by hand: FastAPI's Form() would need
        # python-multipart, which this image does not otherwise need.
        raw = (await request.body()).decode()
        if "json" in request.headers.get("content-type", ""):
            person = str(json.loads(raw or "{}").get("person") or "")
        else:
            person = (parse_qs(raw).get("person") or [""])[0]
        person = person.strip()
        if person != UNKNOWN and person not in TEMPLATES:
            person = UNKNOWN
        with _lock:
            _presenting["id"] = person
        if "text/html" in request.headers.get("accept", ""):
            return RedirectResponse("/", status_code=303)
        return {"presenting": person, "is_mock": True}

    @app.get("/presenting")
    async def get_presenting():
        return {"presenting": presenting(), "is_mock": True}

    return app
