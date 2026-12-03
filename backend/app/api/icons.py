"""
Icons (sys_icons). Spezifikation: docs/specs/PDVM_ICONS_SPEC_V1.md, Regel 1.25.

Lesen von Manifest, Bundle, Dateien und App-Icons ist bewusst ohne Token moeglich (Login-Logo, Favicon, <img>-Verweise);
Icons enthalten nichts Vertrauliches. Die Antworten sind inhaltsadressiert und gecacht, je IP begrenzt. Der Router enthaelt
kein SQL (Regel 1.1); Laden, Pruefen und Schreiben liegen in `icon_service` (Schreiben ueber den zentralen Gateway).
"""
import logging
import re
from typing import Any, Dict, Optional

from fastapi import APIRouter, Depends, File, Form, HTTPException, Request, Response, UploadFile
from fastapi.responses import JSONResponse

from ..core import icon_service as service
from ..core.icon_compose import LAYOUTS, MODES
from ..core.icon_records import KEY_RE_PATTERN
from ..core.pdvm_central_systemsteuerung import get_gcs_session
from ..core.rate_limit import RateLimiter
from ..core.security import get_current_user, require_superadmin_user

router = APIRouter()
logger = logging.getLogger(__name__)

# Je IP und Minute; ein Seitenaufbau holt Manifest, Bundle und einige Dateien
_limiter = RateLimiter(limit=300, window_seconds=60)

HASH_RE = re.compile(r"^[0-9a-f]{16}$")
KEY_RE = re.compile(KEY_RE_PATTERN)
IMMUTABLE = "public, max-age=31536000, immutable"
SECURITY_HEADERS = {"X-Content-Type-Options": "nosniff"}
SVG_HEADERS = {**SECURITY_HEADERS, "Content-Security-Policy": "default-src 'none'; style-src 'unsafe-inline'; sandbox"}


def _guard_public(request: Request) -> None:
    client_ip = request.client.host if request.client else "unknown"
    if not _limiter.allow(client_ip):
        raise HTTPException(status_code=429, detail="Zu viele Anfragen. Bitte später erneut versuchen.")


async def _snapshot() -> service.IconSnapshot:
    try:
        return await service.get_snapshot()
    except Exception as exc:  # z. B. Systempool nicht bereit; Details nur im Log
        logger.error("Icons nicht verfuegbar: %s", exc)
        raise HTTPException(status_code=503, detail="Icons nicht verfügbar")


def _etag_matches(request: Request, etag: str) -> bool:
    header = request.headers.get("if-none-match", "")
    return any(part.strip().removeprefix("W/") == etag for part in header.split(","))


async def get_gcs_instance(current_user: dict = Depends(get_current_user)):
    token = current_user.get("token")
    if not token:
        raise HTTPException(status_code=401, detail="Kein Session-Token gefunden")
    gcs = get_gcs_session(token)
    if not gcs:
        raise HTTPException(status_code=404, detail="Keine GCS-Session gefunden. Bitte Mandant auswählen.")
    if hasattr(gcs, "set_request_context"):
        gcs.set_request_context(actor_ip=current_user.get("client_ip"))
    return gcs


@router.get("/manifest")
async def get_manifest(request: Request) -> Response:
    _guard_public(request)
    snapshot = await _snapshot()
    etag = f'"{snapshot.version}"'
    headers = {"ETag": etag, "Cache-Control": "no-cache", **SECURITY_HEADERS}
    if _etag_matches(request, etag):
        return Response(status_code=304, headers=headers)
    return JSONResponse(snapshot.manifest, headers=headers)


@router.get("/bundle/{name}")
async def get_bundle(name: str, request: Request) -> Response:
    _guard_public(request)
    bundle_hash = name[:-5] if name.endswith(".json") else ""
    if not HASH_RE.match(bundle_hash):
        raise HTTPException(status_code=404, detail="Nicht gefunden")
    snapshot = await _snapshot()
    if bundle_hash != snapshot.bundle_hash:
        raise HTTPException(status_code=404, detail="Bundle ist veraltet")  # Client holt das Manifest neu
    headers = {"Cache-Control": IMMUTABLE, "Vary": "Accept-Encoding", **SECURITY_HEADERS}
    if "gzip" in request.headers.get("accept-encoding", "").lower():
        return Response(snapshot.bundle_gz, media_type="application/json", headers={**headers, "Content-Encoding": "gzip"})
    return Response(snapshot.bundle, media_type="application/json", headers=headers)


@router.get("/file/{file_hash}")
async def get_file(file_hash: str, request: Request) -> Response:
    _guard_public(request)
    if not HASH_RE.match(file_hash):
        raise HTTPException(status_code=404, detail="Nicht gefunden")
    snapshot = await _snapshot()
    entry = snapshot.files.get(file_hash)
    if entry is None:
        raise HTTPException(status_code=404, detail="Nicht gefunden")
    fmt, data = entry
    return Response(data, media_type="image/svg+xml" if fmt == "svg" else "image/png",
                    headers={"Cache-Control": IMMUTABLE, **(SVG_HEADERS if fmt == "svg" else SECURITY_HEADERS)})


@router.get("/app/{name}")
async def get_app_icon(name: str, request: Request, mode: str = "light", layout: str = "full", v: Optional[str] = None) -> Response:
    _guard_public(request)
    key = name[:-4] if name.endswith(".svg") else ""
    if not KEY_RE.match(key):
        raise HTTPException(status_code=404, detail="Nicht gefunden")
    if mode not in MODES or layout not in LAYOUTS:
        raise HTTPException(status_code=400, detail="mode oder layout ungültig")
    snapshot = await _snapshot()
    svg = snapshot.app_svgs.get((key, mode, layout))
    if svg is None:
        raise HTTPException(status_code=404, detail="Nicht gefunden")
    # Mit passendem Hash (aus dem Manifest) ist die Antwort unveraenderlich, sonst nur kurz gueltig
    cache = IMMUTABLE if v and v == snapshot.app_hashes.get(key) else "public, max-age=300"
    return Response(svg, media_type="image/svg+xml", headers={"Cache-Control": cache, **SVG_HEADERS})


@router.get("/catalog")
async def get_catalog(request: Request, language: Optional[str] = None, current_user: dict = Depends(get_current_user)) -> Response:
    snapshot = await _snapshot()
    payload: Dict[str, Any] = service.catalog_for_language(snapshot, language)
    etag = f'"{snapshot.version}-{payload["language"]}"'
    headers = {"ETag": etag, "Cache-Control": "private, no-cache"}
    if _etag_matches(request, etag):
        return Response(status_code=304, headers=headers)
    return JSONResponse(payload, headers=headers)


@router.post("/upload")
async def upload_icon(
    key: str = Form(...),
    label_de: str = Form(...),
    label_en: str = Form(...),
    category: str = Form(""),
    tags_de: str = Form(""),
    tags_en: str = Form(""),
    mono: bool = Form(False),
    file: UploadFile = File(...),
    current_user: dict = Depends(require_superadmin_user),
    gcs=Depends(get_gcs_instance),
) -> Dict[str, Any]:
    if not KEY_RE.match(key):
        raise HTTPException(status_code=400, detail="Schlüssel ungültig (Buchstabe am Anfang, danach Buchstaben, Ziffern, _ und -)")
    data = await file.read(service.MAX_UPLOAD_BYTES)
    try:
        return await service.save_custom_icon(
            gcs=gcs, key=key, label_de=label_de, label_en=label_en, category=category,
            tags_de=tags_de, tags_en=tags_en, mono=mono, data=data,
        )
    except service.IconPermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc))
    except service.IconError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except Exception as exc:
        logger.error("Icon-Upload fehlgeschlagen: %s", exc)
        raise HTTPException(status_code=500, detail="Upload fehlgeschlagen")
