"""Hilfe und Tooltips API (Regel 1.27, Spezifikation docs/specs/PDVM_HILFE_TOOLTIPS_SPEC_V1.md, Abschnitt 9).

Router ohne SQL; die Logik liegt in `app.core.help_service`. Geschrieben wird nur über den zentralen Gateway.

| Endpunkt                                              | Zugriff                         |
|-------------------------------------------------------|---------------------------------|
| GET  /api/help/tooltips?targets=&language=            | angemeldet                      |
| GET  /api/help/coverage?type=&state=                  | Rolle sys_hilfe oder man_hilfe  |
| GET  /api/help/toc?language=&drafts=                  | angemeldet (Sichtbarkeit je Ziel) |
| GET  /api/help/search?q=&language=&drafts=            | angemeldet (nur sichtbare Ziele) |
| GET  /api/help/fields/{dialog\|frame}/{uid}           | angemeldet, Ziel sichtbar       |
| GET  /api/help/{type}/{uid}?language=&context=        | angemeldet, Ziel sichtbar       |
| GET  /api/help/{type}/{uid}/edit                      | Rolle sys_hilfe oder man_hilfe  |
| PUT  /api/help/{scope}/{type}/{uid}                   | Rolle des Geltungsbereichs      |
| POST /api/help/{scope}/{type}/{uid}/approve           | Rolle des Geltungsbereichs      |
| DELETE /api/help/mandant/{type}/{uid}                 | Rolle man_hilfe                 |
| PUT  /api/help/tooltip/{scope}/{type}/{uid}           | Rolle des Geltungsbereichs      |
| POST /api/help/image (multipart: scope, file)         | Rolle des Geltungsbereichs      |
| GET  /api/help/image/{uid}                            | angemeldet                      |
"""
from __future__ import annotations

from typing import Any, Dict, List, Optional

from fastapi import APIRouter, Depends, File, Form, HTTPException, Response, UploadFile
from pydantic import BaseModel, Field

from app.api.gcs import get_gcs_instance
from app.core import help_images, help_service, help_toc
from app.core.help_blocks import HelpValidationError

router = APIRouter()


class HelpLanguageContent(BaseModel):
    title: str = ""
    blocks: List[Dict[str, Any]] = Field(default_factory=list)
    mode: Optional[str] = None  # nur Mandantentexte: replace | append


class HelpSaveRequest(BaseModel):
    languages: Dict[str, Optional[HelpLanguageContent]]
    root: Optional[Dict[str, Any]] = None  # Kapitel: PARENT, SORT, APP


class HelpApproveRequest(BaseModel):
    languages: List[str]


class TooltipSaveRequest(BaseModel):
    texts: Dict[str, Optional[str]]
    approve: bool = False
    context: Optional[str] = None  # Menü-UID eines Menüeintrags


def _bad(exc: Exception) -> HTTPException:
    return HTTPException(status_code=400, detail=str(exc))


def _not_found(exc: Exception) -> HTTPException:
    return HTTPException(status_code=404, detail=str(exc))


@router.get("/toc")
async def get_toc(language: Optional[str] = None, drafts: bool = False, gcs=Depends(get_gcs_instance)) -> Dict[str, Any]:
    """Inhaltsverzeichnis der Anwendungshilfe (Kapitel und Anwendungen); `drafts` nur für Inhaber einer Hilfe-Rolle wirksam."""
    return await help_toc.toc(gcs, language, drafts)


@router.get("/search")
async def get_search(q: str, language: Optional[str] = None, drafts: bool = False, gcs=Depends(get_gcs_instance)) -> Dict[str, Any]:
    return await help_toc.search(gcs, q, language, drafts)


@router.get("/fields/{target_type}/{target_uid}")
async def get_fields(target_type: str, target_uid: str, language: Optional[str] = None, drafts: bool = False, gcs=Depends(get_gcs_instance)) -> Dict[str, Any]:
    """„Felder dieser Maske“: Hilfe der Felder eines Dialogs oder Frames in der Reihenfolge des Frames."""
    try:
        return await help_toc.fields_of(gcs, target_type, target_uid, language, drafts)
    except HelpValidationError as exc:
        raise _bad(exc)
    except help_service.HelpNotFound as exc:
        raise _not_found(exc)


@router.get("/coverage")
async def get_coverage(type: Optional[str] = None, state: Optional[str] = None, gcs=Depends(get_gcs_instance)) -> Dict[str, Any]:
    """Ziele ohne Text, mit Entwurf (zur Prüfung) und ohne englischen Text; nur für Inhaber einer Hilfe-Rolle."""
    if state not in (None, "missing", "draft", "approved"):
        raise HTTPException(status_code=400, detail="state muss missing, draft oder approved sein")
    return await help_service.coverage(gcs, target_type=type, state=state)


@router.get("/tooltips")
async def get_tooltips(targets: str, language: Optional[str] = None, gcs=Depends(get_gcs_instance)) -> Dict[str, Any]:
    """`targets` = kommagetrennte `<Typ>:<UID>[:<Menü-UID>]` (Menüeinträge brauchen ihre Menü-UID)."""
    parsed = []
    for part in [p for p in targets.split(",") if p.strip()]:
        pieces = part.strip().split(":")
        if len(pieces) not in (2, 3):
            raise HTTPException(status_code=400, detail="Ziel erwartet <Typ>:<UID>[:<Menü-UID>]")
        parsed.append((pieces[0], pieces[1], pieces[2] if len(pieces) == 3 else None))
    try:
        return {"tooltips": await help_service.resolve_tooltips(gcs, parsed, language)}
    except HelpValidationError as exc:
        raise _bad(exc)


@router.put("/tooltip/{scope}/{target_type}/{target_uid}")
async def put_tooltip(scope: str, target_type: str, target_uid: str, payload: TooltipSaveRequest, gcs=Depends(get_gcs_instance)) -> Dict[str, Any]:
    try:
        await help_service.save_tooltips(
            gcs, scope, target_type, target_uid, payload.texts, approve_now=payload.approve, context=payload.context)
    except HelpValidationError as exc:
        raise _bad(exc)
    except help_service.HelpNotFound as exc:
        raise _not_found(exc)
    return {"status": "ok"}


@router.post("/image")
async def post_image(scope: str = Form(...), file: UploadFile = File(...), gcs=Depends(get_gcs_instance)) -> Dict[str, Any]:
    """Bild hochladen (Rolle des Geltungsbereichs); Antwort: `uid` für `REF` des Bildblocks."""
    data = await file.read(help_images.max_upload_bytes() + 1)
    try:
        return await help_service.save_image(gcs, scope, data)
    except HelpValidationError as exc:
        raise _bad(exc)


@router.get("/image/{uid}")
async def get_image(uid: str, gcs=Depends(get_gcs_instance)) -> Response:
    """Bild für angemeldete Benutzer; der Inhalt ist über die UID unveränderlich und deshalb dauerhaft zwischenspeicherbar."""
    try:
        fmt, data = await help_service.load_image(gcs, uid)
    except HelpValidationError as exc:
        raise _bad(exc)
    except help_service.HelpNotFound as exc:
        raise _not_found(exc)
    headers = {"Cache-Control": "private, max-age=31536000, immutable", "X-Content-Type-Options": "nosniff", "Vary": "Authorization"}
    if fmt == "svg":
        headers["Content-Security-Policy"] = "default-src 'none'; style-src 'unsafe-inline'; sandbox"
    return Response(data, media_type="image/svg+xml" if fmt == "svg" else "image/png", headers=headers)


@router.get("/{target_type}/{target_uid}")
async def get_help(target_type: str, target_uid: str, response: Response, language: Optional[str] = None, context: Optional[str] = None,
                   gcs=Depends(get_gcs_instance)) -> Dict[str, Any]:
    try:
        result = await help_service.resolve_help(gcs, target_type, target_uid, language, context=context)
    except HelpValidationError as exc:
        raise _bad(exc)
    except help_service.HelpNotFound as exc:
        raise _not_found(exc)
    response.headers["Cache-Control"] = "private, no-cache"
    response.headers["ETag"] = f'"{result["etag"]}"'
    return result


@router.get("/{target_type}/{target_uid}/edit")
async def get_help_edit(target_type: str, target_uid: str, gcs=Depends(get_gcs_instance)) -> Dict[str, Any]:
    try:
        return await help_service.load_edit(gcs, target_type, target_uid)
    except HelpValidationError as exc:
        raise _bad(exc)


@router.put("/{scope}/{target_type}/{target_uid}")
async def put_help(scope: str, target_type: str, target_uid: str, payload: HelpSaveRequest, gcs=Depends(get_gcs_instance)) -> Dict[str, Any]:
    languages: Dict[str, Optional[Dict[str, Any]]] = {}
    for lang, content in payload.languages.items():
        if content is None:
            languages[lang] = None
            continue
        entry: Dict[str, Any] = {"TITLE": content.title, "BLOCKS": content.blocks}
        if content.mode is not None:
            entry["MODE"] = content.mode
        languages[lang] = entry
    try:
        await help_service.save_draft(gcs, scope, target_type, target_uid, languages, root_extra=payload.root)
    except HelpValidationError as exc:
        raise _bad(exc)
    except help_service.HelpNotFound as exc:
        raise _not_found(exc)
    return {"status": "ok"}


@router.post("/{scope}/{target_type}/{target_uid}/approve")
async def post_approve(scope: str, target_type: str, target_uid: str, payload: HelpApproveRequest, gcs=Depends(get_gcs_instance)) -> Dict[str, Any]:
    try:
        kind = help_service.help_records.kind_of_type(target_type)
        await help_service.approve(gcs, scope, kind, target_type, target_uid, payload.languages)
    except HelpValidationError as exc:
        raise _bad(exc)
    except help_service.HelpNotFound as exc:
        raise _not_found(exc)
    return {"status": "ok"}


@router.delete("/mandant/{target_type}/{target_uid}")
async def delete_mandant_help(target_type: str, target_uid: str, gcs=Depends(get_gcs_instance)) -> Dict[str, Any]:
    try:
        return {"status": "ok", "removed": await help_service.reset_mandant(gcs, target_type, target_uid)}
    except HelpValidationError as exc:
        raise _bad(exc)
