"""
Authentication and Security
JWT tokens, password hashing
"""
from datetime import datetime, timedelta
import logging
import uuid
from typing import Any, Optional, Set
from jose import JWTError, jwt
from passlib.context import CryptContext
from fastapi import Depends, HTTPException, Request, status
from fastapi.security import OAuth2PasswordBearer
from app.core.config import settings

logger = logging.getLogger(__name__)

# Password hashing
pwd_context = CryptContext(schemes=["bcrypt"], deprecated="auto")

# OAuth2 scheme
oauth2_scheme = OAuth2PasswordBearer(tokenUrl="/api/auth/login")

def verify_password(plain_password: str, hashed_password: str) -> bool:
    """Verify password against hash"""
    return pwd_context.verify(plain_password, hashed_password)

def get_password_hash(password: str) -> str:
    """Hash password"""
    return pwd_context.hash(password)

def create_access_token(data: dict, expires_delta: Optional[timedelta] = None) -> str:
    """Create JWT access token"""
    to_encode = data.copy()
    
    if expires_delta:
        expire = datetime.utcnow() + expires_delta
    else:
        expire = datetime.utcnow() + timedelta(minutes=settings.ACCESS_TOKEN_EXPIRE_MINUTES)
    
    # Make tokens unique per login/session.
    # Without iat/jti, two logins within the same second can produce identical JWTs,
    # which can accidentally reuse in-memory GCS sessions.
    now = datetime.utcnow()
    to_encode.update(
        {
            "exp": expire,
            "iat": int(now.timestamp()),
            "jti": str(uuid.uuid4()),
        }
    )
    encoded_jwt = jwt.encode(to_encode, settings.SECRET_KEY, algorithm=settings.ALGORITHM)
    
    return encoded_jwt

PASSWORD_CHANGE_PATHS = ("/auth/password-change", "/auth/logout")


def is_password_change_path(path: str) -> bool:
    """Endpunkte, die ein Token mit ausstehendem Passwortwechsel (Claim `pwc`) benutzen darf."""
    normalized = str(path or "").rstrip("/")
    return any(normalized.endswith(allowed) for allowed in PASSWORD_CHANGE_PATHS)


async def get_current_user(request: Request, token: str = Depends(oauth2_scheme)) -> dict:
    """
    Validate JWT token and return user data from token payload.
    
    NO DATABASE LOOKUPS - all user data comes from JWT payload.
    This makes token validation fast and stateless.
    
    Returns:
        User-dict mit sub (user_id), email, name aus JWT payload
    """
    credentials_exception = HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Could not validate credentials",
        headers={"WWW-Authenticate": "Bearer"},
    )
    
    try:
        # JWT Token dekodieren und Signatur verifizieren
        payload = jwt.decode(token, settings.SECRET_KEY, algorithms=[settings.ALGORITHM])
        
        # User-ID ist zwingend erforderlich
        user_id: str = payload.get("sub")
        if user_id is None:
            raise credentials_exception
        
        # User-Daten aus Token-Payload extrahieren (no DB lookup!)
        user_data = {
            "sub": user_id,  # User-ID (UUID)
            "email": payload.get("email"),
            "name": payload.get("name"),
            "user_data": payload.get("user_data", {}),  # Vollständige JSONB-Daten (MEINEAPPS, etc.)
            "token": token,  # JWT-Token für GCS-Session-Lookup
            "pwc": payload.get("pwc") is True,  # Passwortwechsel ausstehend: Token ist eingeschränkt (siehe unten)
            "client_ip": request.client.host if request and request.client else None,
            "user_agent": request.headers.get("user-agent") if request else None,
        }

        # Ausstehender Passwortwechsel (maschinelles Passwort): das Token erlaubt nur den Wechsel und die Abmeldung.
        # Das Frontend erzwingt den Wechsel nicht allein (Login-Frame-Spec F2); danach stellt der Server ein neues Token aus.
        if user_data["pwc"] and not is_password_change_path(request.url.path if request else ""):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Passwortänderung erforderlich",
            )

        user_data["user_data"] = await _with_effective_roles(token, user_data["user_data"])

        return user_data

    except JWTError:
        raise credentials_exception


async def _with_effective_roles(token: str, user_data: Any) -> Any:
    """Ersetzt in den Token-Nutzdaten (nur in dieser Anfrage, nichts wird gespeichert) die Rollen durch die wirksamen Rollen
    der Mandanten-Session (Systemrollen + Rollen im Mandanten). Ohne Session oder bei Fehlern bleiben die Token-Rollen."""
    try:
        from app.core import access_service
        from app.core.pdvm_central_systemsteuerung import peek_gcs_session

        gcs = peek_gcs_session(token)
        if gcs is None:
            return user_data
        snapshot = await access_service.get_access(gcs)
    except Exception as exc:
        logger.warning("Wirksame Rollen nicht ermittelt, Token-Rollen gelten: %s", exc)
        return user_data
    data = dict(user_data) if isinstance(user_data, dict) else {}
    permissions = dict(data.get("PERMISSIONS")) if isinstance(data.get("PERMISSIONS"), dict) else {}
    permissions["ROLES"] = sorted(snapshot.roles)
    data["PERMISSIONS"] = permissions
    return data


def has_admin_rights(current_user: dict) -> bool:
    """
    Zentraler Admin-Check fuer API-Guards.

    Einzige Rollenquelle ist `asy_benutzer.PERMISSIONS.ROLES` (Berechtigungskonzept, Phase 0). Die frueheren Nebenquellen
    `SECURITY.IS_ADMIN`, `SECURITY.ROLE(S)` und `SETTINGS.MODE` zaehlen nicht mehr.
    """
    return bool(_normalized_security_roles(current_user).intersection({"admin", "superadmin"}))


def _normalized_security_roles(current_user: dict) -> Set[str]:
    """Liest die Rollen aus `user_data.PERMISSIONS.ROLES` (Liste oder CSV), klein geschrieben."""
    if not isinstance(current_user, dict):
        return set()

    user_data = current_user.get("user_data")
    if not isinstance(user_data, dict):
        return set()

    permissions = user_data.get("PERMISSIONS")
    permissions = permissions if isinstance(permissions, dict) else {}

    raw = permissions.get("ROLES")
    if isinstance(raw, str):
        raw = raw.split(",")
    if not isinstance(raw, (list, tuple, set)):
        return set()
    return {str(item or "").strip().lower() for item in raw if str(item or "").strip()}


def has_develop_rights(current_user: dict) -> bool:
    """Zentraler Develop-Check fuer API-Guards (Rolle `develop`, Altschreibweise `developer`)."""
    roles = _normalized_security_roles(current_user)
    return bool(roles.intersection({"develop", "developer"}))


def has_admin_or_develop_rights(current_user: dict) -> bool:
    """Erlaubt Zugriff fuer Admin oder Develop-Rollen."""
    return has_admin_rights(current_user) or has_develop_rights(current_user)


def has_superadmin_rights(current_user: dict) -> bool:
    """Rolle 'superadmin' (asy_benutzer.PERMISSIONS.ROLES): darf Mandanten anlegen und deren Datenbank aufbauen."""
    return "superadmin" in _normalized_security_roles(current_user)


def has_overlay_rights(current_user: dict) -> bool:
    """Rolle 'overlay' (asy_benutzer.PERMISSIONS.ROLES): darf Mandanten-Overlays/Theme-Einstellungen aendern.

    Bewusst unabhaengig von 'admin': Die Rolle wird ausdruecklich vergeben.
    """
    return "overlay" in _normalized_security_roles(current_user)


def has_vorlagen_rights(current_user: dict) -> bool:
    """Rolle 'vorlagen' (asy_benutzer.PERMISSIONS.ROLES): pflegt die Systemvorlagen (sys_textvorlagen).

    Wie 'overlay' unabhaengig von 'admin' und ausdruecklich vergeben.
    """
    return "vorlagen" in _normalized_security_roles(current_user)


def normalized_roles(user_data: Any) -> Set[str]:
    """Normalisierte Rollen aus Benutzerdaten (z. B. gcs.benutzer.data), gleiche Regeln wie bei den API-Guards."""
    return _normalized_security_roles({"user_data": user_data if isinstance(user_data, dict) else {}})


def session_roles(gcs: Any) -> Set[str]:
    """Wirksame Rollen der Mandanten-Session: Systemrollen und Rollen im angemeldeten Mandanten (`access_service`).

    Ohne gebildeten Zugriff (z. B. direkt nach dem Login) gelten die Rollen aus den Benutzerdaten der Session.
    """
    from app.core import access_service

    snapshot = access_service.peek(gcs)
    if snapshot is not None:
        return set(snapshot.roles)
    return normalized_roles(getattr(getattr(gcs, "benutzer", None), "data", None))


def session_has_admin_rights(gcs: Any) -> bool:
    """Admin-Check anhand der wirksamen Rollen der GCS-Session (Mandant beachtet, keine JWT-Nutzdaten)."""
    return bool(session_roles(gcs).intersection({"admin", "superadmin"}))


async def require_overlay_user(current_user: dict = Depends(get_current_user)) -> dict:
    """Dependency: erlaubt nur Benutzer mit der Rolle 'overlay'."""
    if has_overlay_rights(current_user):
        return current_user

    raise HTTPException(
        status_code=status.HTTP_403_FORBIDDEN,
        detail="Rolle 'overlay' erforderlich",
    )


async def require_superadmin_user(current_user: dict = Depends(get_current_user)) -> dict:
    """Dependency: erlaubt nur Benutzer mit der Rolle 'superadmin' (Mandanten anlegen/aufbauen)."""
    if has_superadmin_rights(current_user):
        return current_user

    raise HTTPException(
        status_code=status.HTTP_403_FORBIDDEN,
        detail="Rolle 'superadmin' erforderlich",
    )


async def require_admin_user(current_user: dict = Depends(get_current_user)) -> dict:
    """Dependency: erlaubt nur Admin-User."""
    if has_admin_rights(current_user):
        return current_user

    raise HTTPException(
        status_code=status.HTTP_403_FORBIDDEN,
        detail="Admin-Recht erforderlich",
    )


async def require_admin_or_develop_user(current_user: dict = Depends(get_current_user)) -> dict:
    """Dependency: erlaubt Admin- oder Develop-User."""
    if has_admin_or_develop_rights(current_user):
        return current_user

    raise HTTPException(
        status_code=status.HTTP_403_FORBIDDEN,
        detail="Admin- oder Develop-Recht erforderlich",
    )
