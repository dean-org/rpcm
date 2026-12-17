"""SYNTHETIC biometric samples for the MOCK scanner and the MOCK BIMS.

=====================================================================
  NOT REAL BIOMETRICS. Nothing here was captured from a person.
=====================================================================

Each fictional ProGres individual gets three ISO/IEC 19794:2011 records, drawn
by this file from their ProGres ID alone:

    Finger   ISO 19794-4:2011 finger image   (Left_Index.iso)
    Face     ISO 19794-5:2011 face image     (Face.iso)
    Iris     ISO 19794-6:2011 iris image     (Left_Iris.iso)

The picture inside each record is a small greyscale PNG: a whorl of ridges, a
cartoon face, a ringed iris. They are recognisably the right KIND of image and
different for every person, and they are made up. Each PNG carries a text chunk
saying so.

WHO USES IT
  * The MOCK scanner (MOSIP MockMDS, mocks/mock-mds) - its image build runs
    this file to write one MockMDS "profile" per person:
        Profile/<ProGres ID>/Auth/{Left_Index,Face,Left_Iris}.iso
    plus Profile/Default/Auth/... for a person nobody enrolled.
  * The MOCK BIMS (bims.py) - to match, it draws the record of the ID that was
    typed and compares it with the decrypted capture, byte for byte.

  The two never share a file, so this MUST give the same bytes everywhere:
  integer arithmetic only (no floating point, no sin/cos that could differ by
  one bit between C libraries), SHA-256 for every "random" choice, and zlib at
  level 0 ("stored", no compression choices to make). The header layout copies
  MOSIP's own sample records (MockMDS Profile/Default/Auth), with only the
  lengths, sizes, date and image format changed; MOSIP's biometrics-util
  decoders read these records (checked when the MockMDS image is built).

Standard library only: the MockMDS build runs it with nothing installed.

    python3 biometric_samples.py PROFILE_DIR CATALOGUE.json   # write profiles
"""

import hashlib
import json
import struct
import sys
import zlib
from functools import lru_cache
from math import isqrt
from pathlib import Path

# Changing this changes every person's biometrics. There is no reason to.
SEED = "RPCMS-SYNTHETIC-BIOMETRICS-v1"
NOTICE = b"RPCMS MOCK - SYNTHETIC - NOT A REAL BIOMETRIC"

# The person in MockMDS's Default profile: enrolled nowhere, so never matches.
UNENROLLED = "UNENROLLED-PERSON"

# modality -> the file MockMDS reads for an Auth capture of that modality
FILES = {"Finger": "Left_Index.iso", "Face": "Face.iso", "Iris": "Left_Iris.iso"}

# 2026-01-01 00:00:00.000 - one fixed capture time, so the bytes never change.
_CAPTURED = struct.pack(">HBBBBBH", 2026, 1, 1, 0, 0, 0, 0)


# ------------------------------------------------------------- randomness
class _Stream:
    """Deterministic bytes from SHA-256 of a label."""

    def __init__(self, *label):
        self._key = "|".join((SEED,) + tuple(str(x) for x in label)).encode()
        self._n = 0
        self._buf = b""

    def byte(self) -> int:
        if not self._buf:
            self._buf = hashlib.sha256(self._key + self._n.to_bytes(4, "big")).digest()
            self._n += 1
        b, self._buf = self._buf[0], self._buf[1:]
        return b

    def pick(self, lo: int, hi: int) -> int:
        """An integer in [lo, hi]."""
        return lo + (self.byte() << 8 | self.byte()) % (hi - lo + 1)


def _noise(x: int, y: int, salt: int) -> int:
    """A cheap, platform-independent 0..255 value per pixel."""
    h = (x * 374761393 + y * 668265263 + salt * 2246822519) & 0xFFFFFFFF
    h = ((h ^ (h >> 13)) * 1274126177) & 0xFFFFFFFF
    return (h ^ (h >> 16)) & 0xFF


# ------------------------------------------------------------------ images
def _finger(pid: str) -> tuple[int, int, bytes]:
    """A fingertip: elliptical whorl ridges, warped per person."""
    w, h = 128, 160
    s = _Stream(pid, "Finger")
    cx, cy = s.pick(52, 76), s.pick(62, 98)
    ax, ay = s.pick(6, 11), s.pick(6, 11)          # ridge ellipse shape
    period = s.pick(7, 10)                          # pixels per ridge pair
    # A coarse 5 x 6 grid of offsets, interpolated: makes each whorl irregular.
    gw, gh, cell = 5, 6, 32
    grid = [[s.pick(0, period * 6) for _ in range(gw + 1)] for _ in range(gh + 1)]
    salt = s.pick(0, 65535)
    out = bytearray()
    for y in range(h):
        gy, fy = divmod(y, cell)
        for x in range(w):
            # outside the fingertip: paper white
            dx, dy = x - 64, y - 84
            if dx * dx * 76 * 76 + dy * dy * 60 * 60 > 60 * 60 * 76 * 76:
                out.append(250)
                continue
            gx, fx = divmod(x, cell)
            top = grid[gy][gx] * (cell - fx) + grid[gy][gx + 1] * fx
            bot = grid[gy + 1][gx] * (cell - fx) + grid[gy + 1][gx + 1] * fx
            warp = (top * (cell - fy) + bot * fy) // (cell * cell)
            d = isqrt(ax * (x - cx) ** 2 + ay * (y - cy) ** 2) // 3 + warp
            phase = d % period
            ridge = abs(2 * phase - period) * 255 // period   # triangle wave
            out.append(max(0, min(255, 35 + ridge * 180 // 255 + _noise(x, y, salt) % 15)))
    return w, h, bytes(out)


def _face(pid: str) -> tuple[int, int, bytes]:
    """A cartoon face: head, hair, eyes, nose, mouth, shoulders."""
    w, h = 96, 120
    s = _Stream(pid, "Face")
    bg, skin, hair = s.pick(200, 235), s.pick(90, 170), s.pick(20, 70)
    cx, cy = 48, s.pick(54, 60)
    rx, ry = s.pick(26, 32), s.pick(34, 40)
    hairline = cy - ry + s.pick(10, 18)
    eye_dx, eye_y, eye_r = s.pick(9, 13), cy - s.pick(4, 9), s.pick(3, 5)
    mouth_y, mouth_w = cy + s.pick(15, 21), s.pick(7, 12)
    nose_len = s.pick(6, 11)
    salt = s.pick(0, 65535)

    def inside(x, y, ex, ey, erx, ery):
        return (x - ex) ** 2 * ery * ery + (y - ey) ** 2 * erx * erx <= erx * erx * ery * ery

    out = bytearray()
    for y in range(h):
        for x in range(w):
            v = bg
            if y > cy + ry - 6 and abs(x - cx) < 20 + (y - (cy + ry - 6)) * 2:
                v = skin - 25                                   # neck and shoulders
            if inside(x, y, cx, cy, rx, ry):
                v = hair if y < hairline else skin
                for side in (-1, 1):
                    if inside(x, y, cx + side * eye_dx, eye_y, eye_r + 2, eye_r):
                        v = 235                                 # white of the eye
                    if inside(x, y, cx + side * eye_dx, eye_y, eye_r - 1, eye_r - 1):
                        v = 25                                  # pupil
                if abs(x - cx) <= 1 and eye_y + 3 < y < eye_y + 3 + nose_len:
                    v = skin - 40                               # nose
                if abs(y - mouth_y) <= 1 and abs(x - cx) <= mouth_w:
                    v = 40                                      # mouth
            elif inside(x, y, cx, cy - 4, rx + 3, ry + 1) and y < hairline + 4:
                v = hair                                        # hair outline
            out.append(max(0, min(255, v + _noise(x, y, salt) % 7 - 3)))
    return w, h, bytes(out)


def _angle(dx: int, dy: int) -> int:
    """An integer stand-in for the angle of (dx, dy): 0..4095, monotonic."""
    s = abs(dx) + abs(dy)
    if s == 0:
        return 0
    if dy >= 0:
        return dy * 1024 // s if dx >= 0 else 1024 + (-dx) * 1024 // s
    return 2048 + (-dy) * 1024 // s if dx < 0 else 3072 + dx * 1024 // s


def _iris(pid: str) -> tuple[int, int, bytes]:
    """An eye: pupil, a ringed and spoked iris, eyelids."""
    w, h = 128, 96
    s = _Stream(pid, "Iris")
    cx, cy = 64 + s.pick(0, 6) - 3, 48 + s.pick(0, 4) - 2
    pupil, iris = s.pick(9, 15), s.pick(30, 37)
    spokes = s.pick(18, 40)
    tones = [s.pick(60, 150) for _ in range(spokes)]
    ring = s.pick(3, 6)
    lid_top, lid_bot = s.pick(26, 32), s.pick(30, 36)
    salt = s.pick(0, 65535)
    out = bytearray()
    for y in range(h):
        for x in range(w):
            dx, dy = x - cx, y - cy
            r = isqrt(dx * dx + dy * dy)
            if r <= pupil:
                v = 18
            elif r <= iris:
                k = _angle(dx, dy) * spokes // 4096
                v = tones[k] + (25 if (r // ring) % 2 else 0)
            else:
                v = 215                                         # sclera
            if y < cy - lid_top + dx * dx // 90 or y > cy + lid_bot - dx * dx // 110:
                v = 165                                         # eyelids
            out.append(max(0, min(255, v + _noise(x, y, salt) % 9 - 4)))
    return w, h, bytes(out)


# --------------------------------------------------------------------- PNG
def _chunk(kind: bytes, data: bytes) -> bytes:
    return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))


def png(width: int, height: int, grey: bytes) -> bytes:
    """8-bit greyscale PNG; zlib level 0, so the same bytes on every machine."""
    rows = b"".join(b"\x00" + grey[y * width:(y + 1) * width] for y in range(height))
    return (b"\x89PNG\r\n\x1a\n"
            + _chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 0, 0, 0, 0))
            + _chunk(b"tEXt", b"Comment\x00" + NOTICE)
            + _chunk(b"IDAT", zlib.compress(rows, 0))
            + _chunk(b"IEND", b""))


# ----------------------------------------------------- ISO 19794:2011 records
def _finger_iso(width: int, height: int, image: bytes) -> bytes:
    # Representation, laid out as MOSIP's sample Left_Index.iso.
    body = (_CAPTURED
            + b"\x00" + b"\x00\x00" + b"\x00\x00"       # device technology, vendor, type
            + b"\x01" + b"\x32\x00\x0f\x00\x0f"         # 1 quality block: 50, vendor 15, algo 15
            + b"\x07" + b"\x00"                         # left index finger, representation 0
            + b"\x01" + struct.pack(">HHHH", 500, 500, 500, 500)  # ppi, scan and image rates
            + b"\x08" + b"\x06" + b"\x1d"               # 8-bit, PNG (6), impression type
            + struct.pack(">HH", width, height)
            + struct.pack(">I", len(image)) + image)
    rep = struct.pack(">I", 4 + len(body)) + body
    head = b"FIR\x00" + b"020\x00"
    # representations, certification flag, number of distinct finger positions
    return head + struct.pack(">I", 8 + 4 + 2 + 1 + 1 + len(rep)) + b"\x00\x01" + b"\x00" + b"\x01" + rep


def _face_iso(width: int, height: int, image: bytes) -> bytes:
    # Representation, laid out as MOSIP's sample Face.iso.
    body = (_CAPTURED
            + b"\x05" + b"\x00\x00" + b"\x00\x00"       # device technology, vendor, type
            + b"\x01" + b"\x28\x00\x01\x00\x01"         # 1 quality block: 40, vendor 1, algo 1
            + b"\x00\x00"                               # no landmark points
            + b"\xff" + b"\x00" + b"\x00" + b"\x00"     # gender unknown, eye/hair/height unset
            + b"\x00\x00\x00" + b"\x00\x00"             # property mask, expression
            + b"\x00\x00\x00" + b"\x00\x00\x00"         # pose angles, uncertainty
            + b"\x01" + b"\x03"                         # full frontal, PNG (3)
            + struct.pack(">HH", width, height)
            + b"\x00" + b"\x00\x00" + b"\x00"           # sampling rate, post-processing, cross ref
            + b"\x03"                                   # colour space: 8-bit greyscale
            + struct.pack(">I", len(image)) + image)
    rep = struct.pack(">I", 4 + len(body)) + body
    head = b"FAC\x00" + b"030\x00"
    return (head + struct.pack(">I", 8 + 4 + 2 + 1 + 2 + len(rep))
            + b"\x00\x01" + b"\x00" + b"\x00\x00" + rep)


def _iris_iso(width: int, height: int, image: bytes) -> bytes:
    # Representation, laid out as MOSIP's sample Left_Iris.iso.
    body = (_CAPTURED
            + b"\x00" + b"\x00\x00" + b"\x00\x00"       # device technology, vendor, type
            + b"\x01" + b"\x50\x00\x00\x00\x00"         # 1 quality block: 80
            + b"\x00\x01"                               # representation 1
            + b"\x02" + b"\x07"                         # left eye, cropped and masked
            + b"\x0e" + b"\x40"                         # MONO_PNG (14), lossless
            + struct.pack(">HH", width, height)
            + b"\x08" + b"\x00\x00"                     # 8-bit, range unknown
            + b"\xff\xff" + b"\xff\xff"                 # roll angle and uncertainty unknown
            + b"\x00" * 12                              # iris centre and diameter unknown
            + struct.pack(">I", len(image)) + image)
    rep = struct.pack(">I", 4 + len(body)) + body
    head = b"IIR\x00" + b"020\x00"
    return head + struct.pack(">I", 8 + 4 + 2 + 1 + 1 + len(rep)) + b"\x00\x01" + b"\x00" + b"\x01" + rep


_DRAW = {"Finger": (_finger, _finger_iso), "Face": (_face, _face_iso), "Iris": (_iris, _iris_iso)}


@lru_cache(maxsize=256)
def iso_record(person: str, modality: str) -> bytes:
    """The ISO 19794 record MockMDS sends when `person` presents `modality`."""
    draw, wrap = _DRAW[modality]
    w, h, grey = draw(person)
    return wrap(w, h, png(w, h, grey))


def write_profile(profile_dir: Path, person: str, name: str | None = None) -> None:
    auth = Path(profile_dir) / (name or person) / "Auth"
    auth.mkdir(parents=True, exist_ok=True)
    for modality, filename in FILES.items():
        (auth / filename).write_bytes(iso_record(person, modality))


def main(argv: list[str]) -> int:
    if len(argv) != 3:
        print(__doc__.strip().splitlines()[-1].strip(), file=sys.stderr)
        return 2
    out, catalogue = Path(argv[1]), json.loads(Path(argv[2]).read_text())
    people = [i["progres_id"] for i in catalogue["individuals"]]
    write_profile(out, UNENROLLED, name="Default")
    for pid in people:
        write_profile(out, pid)
    print(f"wrote {len(people)} synthetic profiles (+ Default, unenrolled) to {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
