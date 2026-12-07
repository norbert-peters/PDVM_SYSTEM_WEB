"""Hilfe Phase 3: Bilder (Prüfung, UID, Speichern, Auslieferung). Spezifikation PDVM_HILFE_TOOLTIPS_SPEC_V1.md, Abschnitt 7."""
import struct
import sys
import uuid
import zlib
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))

from app.core import help_images as images  # noqa: E402
from app.core import help_service as service  # noqa: E402
from app.core import icon_files  # noqa: E402
from app.core.help_blocks import HelpValidationError  # noqa: E402
from test_help_phase1 import EDITOR, client, run, session, store  # noqa: E402,F401  (Fixtures und Hilfsfunktionen)

SVG = '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24"><path d="M1 1h22v22H1z" fill="#ff0000"/></svg>'


def png(width=16, height=16, padding=0):
    def chunk(kind, body):
        return struct.pack(">I", len(body)) + kind + body + struct.pack(">I", zlib.crc32(kind + body) & 0xFFFFFFFF)

    header = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    pixels = zlib.compress(b"\x00" * ((width * 3 + 1) * height))
    return icon_files.PNG_SIGNATURE + chunk(b"IHDR", header) + chunk(b"IDAT", pixels) + chunk(b"tEXt", b"x" * padding) + chunk(b"IEND", b"")


def test_png_and_svg_are_checked_with_the_help_limits():
    file, file_hash = images.prepare_upload(png(1200, 900))  # größer als ein Icon, aber im Rahmen der Hilfe
    assert file["FORMAT"] == "png" and (file["WIDTH"], file["HEIGHT"]) == (1200, 900)
    assert images.prepare_upload(SVG.encode())[0]["FORMAT"] == "svg"
    assert images.image_uid(file_hash) == images.image_uid(images.prepare_upload(png(1200, 900))[1])
    assert images.image_uid(file_hash) != images.image_uid(images.prepare_upload(png(10, 10))[1])
    for bad in (png(1601, 10), png(10, 1201), png(10, 10, padding=410 * 1024), b"GIF89a", b"\xff\xd8\xff\xe0", b"<html></html>",
                b"<svg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 1 1'><script/></svg>"):
        with pytest.raises(HelpValidationError):
            images.prepare_upload(bad)


def test_icon_limits_stay_unchanged():
    with pytest.raises(icon_files.IconFileError):
        icon_files.inspect_png(png(300, 300))
    assert icon_files.inspect_png(png(256, 256))["width"] == 256


def test_image_record_guard_binds_uid_to_content():
    file, file_hash = images.prepare_upload(png())
    uid = images.image_uid(file_hash)
    record = images.build_record("sys_beschreibungen", uid, file, file_hash, "2026340.0")
    assert images.is_image_record(record) and images.apply_image_rules(uid=uid, new=record)["ROOT"]["HASH"] == file_hash
    with pytest.raises(HelpValidationError, match="UID"):
        images.apply_image_rules(uid=uuid.uuid4(), new=record)
    with pytest.raises(HelpValidationError, match="Gruppen"):
        images.apply_image_rules(uid=uid, new={**record, "DE-DE": {}})
    swapped = {**record, "FILE": {**record["FILE"], "DATA": images.prepare_upload(png(5, 5))[0]["DATA"]}}
    with pytest.raises(HelpValidationError, match="UID"):
        images.apply_image_rules(uid=uid, new=swapped)  # anderer Inhalt unter alter UID: Bilder sind unveränderlich


def upload(client, data, scope="system", name="b.png"):
    return client.post("/api/help/image", data={"scope": scope}, files={"file": (name, data)})


@pytest.fixture
def api(client, monkeypatch):
    async def total(gcs, table):
        return 0

    monkeypatch.setattr(service, "_image_bytes_total", total)
    return client


def test_upload_and_delivery(api):
    first = upload(api, png(40, 30))
    assert first.status_code == 200 and first.json()["created"] is True and first.json()["width"] == 40
    again = upload(api, png(40, 30))
    assert again.json()["uid"] == first.json()["uid"] and again.json()["created"] is False  # kein Duplikat
    got = api.get(f"/api/help/image/{first.json()['uid']}")
    assert got.status_code == 200 and got.headers["content-type"] == "image/png" and got.content == png(40, 30)
    assert "immutable" in got.headers["cache-control"] and got.headers["x-content-type-options"] == "nosniff"
    svg = upload(api, SVG.encode(), name="b.svg").json()
    shown = api.get(f"/api/help/image/{svg['uid']}")
    assert shown.headers["content-type"] == "image/svg+xml" and "sandbox" in shown.headers["content-security-policy"]


def test_upload_roles_and_errors(api):
    uid = upload(api, png()).json()["uid"]
    assert upload(api, png(), scope="mandant").status_code == 403  # sys_hilfe darf nicht in den Mandanten schreiben
    assert upload(api, png(), scope="egal").status_code == 400
    assert upload(api, b"kein Bild").status_code == 400
    api.current["gcs"] = session()
    assert upload(api, png(3, 3)).status_code == 403
    assert api.get(f"/api/help/image/{uid}").status_code == 200  # Lesen darf jeder angemeldete Benutzer
    assert api.get(f"/api/help/image/{uuid.uuid4()}").status_code == 404
    assert api.get("/api/help/image/kein-guid").status_code == 400
    api.current["gcs"] = session(mandant_roles=["man_hilfe"])
    own = upload(api, png(4, 4), scope="mandant").json()
    assert api.get(f"/api/help/image/{own['uid']}").status_code == 200


def test_image_storage_limit(api, monkeypatch):
    async def full(gcs, table):
        return 30 * 1024 * 1024

    monkeypatch.setattr(service, "_image_bytes_total", full)
    assert upload(api, png(7, 7)).status_code == 400
