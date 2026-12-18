"""eSignet's login page says "ProGres ID", never MOSIP's "UIN/VID".

The words come from oidc-ui's locale files, not from eSignet's settings, so
docker-compose.esignet.yaml mounts our copies over the image's (18 Dec 2026).
RPCMS identifies a person by their ProGres ID; "UIN/VID" means nothing at a
distribution desk in Uganda.
"""
import json
import pathlib
import re

HERE = pathlib.Path(__file__).resolve().parent.parent
LOCALES = HERE / "docker" / "esignet" / "locales"
COMPOSE = HERE / "docker-compose.esignet.yaml"


def strings(node, path=""):
    if isinstance(node, dict):
        for key, value in node.items():
            yield from strings(value, f"{path}.{key}")
    elif isinstance(node, str):
        yield path, node


def test_no_uin_or_vid_is_shown():
    en = json.loads((LOCALES / "en.json").read_text(encoding="utf-8"))
    shown = [(p, s) for p, s in strings(en) if re.search(r"\b(UIN|VID|NIN)\b", s)]
    assert shown == []


def test_the_login_box_asks_for_the_progres_id():
    en = json.loads((LOCALES / "en.json").read_text(encoding="utf-8"))
    assert en["loginOptions"]["input"]["label"]["vid"] == "ProGres ID"
    assert en["loginOptions"]["buttons"]["vid"] == "ProGres ID"
    assert en["loginOptions"]["input"]["placeholder"]["vid"] == "e.g. UGA-00700099"


def test_only_english_is_offered():
    # The other languages would still say UIN/VID.
    default = json.loads((LOCALES / "default.json").read_text(encoding="utf-8"))
    assert default["languages_2Letters"] == {"en": "English"}


def test_the_compose_file_mounts_both():
    compose = COMPOSE.read_text()
    for name in ("en.json", "default.json"):
        assert (f"./docker/esignet/locales/{name}:/usr/share/nginx/html/locales/{name}:ro"
                in compose), name


def test_browsers_recheck_the_locale_files():
    # nginx sent them with no caching rule, so a browser that had seen MOSIP's
    # wording kept showing "UIN/VID" after the files changed.
    conf = (HERE / "docker" / "esignet" / "nginx.conf").read_text()
    block = conf[conf.index("location /locales/"):]
    block = block[:block.index("}")]
    assert 'add_header Cache-Control "no-cache"' in block
