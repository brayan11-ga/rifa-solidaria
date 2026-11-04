import hmac
from datetime import datetime, timedelta, timezone

from fastapi import Depends, HTTPException, Request, Response, status
from sqlalchemy.orm import Session
from sqlalchemy.orm.attributes import set_committed_value

from app.core.config import settings
from app.core.security import hash_session_secret
from app.db.session import get_db
from app.models.admin_session import AdminSession
from app.models.admin_user import AdminUser

UNSAFE_METHODS = {"POST", "PUT", "PATCH", "DELETE"}


def get_current_admin_user(
    request: Request,
    response: Response,
    db: Session = Depends(get_db),
) -> AdminUser:
    credentials_exception = HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="La sesión no es válida o ha vencido.",
    )
    secret = request.cookies.get(settings.ADMIN_SESSION_COOKIE)
    if not secret:
        raise credentials_exception

    session = db.query(AdminSession).filter(AdminSession.token_hash == hash_session_secret(secret)).first()
    if session is None or session.revoked_at is not None:
        raise credentials_exception
    now = datetime.now(timezone.utc)
    expires_at = session.expires_at
    if expires_at.tzinfo is None:
        expires_at = expires_at.replace(tzinfo=timezone.utc)
    if expires_at <= now:
        raise credentials_exception

    csrf_cookie = request.cookies.get(settings.ADMIN_CSRF_COOKIE, "")
    csrf_cookie_valid = bool(csrf_cookie) and hmac.compare_digest(
        hash_session_secret(csrf_cookie), session.csrf_token_hash
    )
    if request.method in UNSAFE_METHODS:
        origin = request.headers.get("origin")
        if origin and origin.rstrip("/") not in settings.cors_origins:
            raise HTTPException(status_code=403, detail="Origen no permitido.")
        csrf_header = request.headers.get("x-csrf-token", "")
        if (
            not csrf_cookie_valid
            or not csrf_header
            or not hmac.compare_digest(csrf_cookie, csrf_header)
        ):
            raise HTTPException(status_code=403, detail="La verificación de seguridad falló. Recarga la página.")

    user = db.query(AdminUser).filter(AdminUser.id == session.admin_id).first()
    if user is None or not user.is_active or user.role not in {"ADMIN", "SUPER_ADMIN"}:
        raise credentials_exception

    # A sliding 30-day expiry keeps active administrators signed in while leaving
    # sessions revocable immediately when an account is deactivated or logs out.
    user_id = user.id
    role = user.role
    session.last_seen_at = now
    renewed_expiry = now + timedelta(days=settings.ADMIN_SESSION_DAYS)
    session.expires_at = renewed_expiry
    db.commit()
    # SessionLocal expires ORM attributes on commit. Preserve the role we just
    # validated so a Super Admin route can start its own explicit transaction
    # without an intervening lazy load starting an implicit transaction.
    set_committed_value(user, "id", user_id)
    set_committed_value(user, "role", role)
    _set_session_cookie(response, secret, renewed_expiry, settings.ADMIN_SESSION_COOKIE, httponly=True)
    if csrf_cookie_valid:
        _set_session_cookie(response, csrf_cookie, renewed_expiry, settings.ADMIN_CSRF_COOKIE, httponly=False)
    return user


def require_super_admin(current_user: AdminUser = Depends(get_current_admin_user)) -> AdminUser:
    if current_user.role != "SUPER_ADMIN":
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Se requiere acceso de Super Admin.")
    return current_user


def _set_session_cookie(response: Response, value: str, expires_at: datetime, name: str, *, httponly: bool) -> None:
    # SQLite does not preserve timezone metadata for DateTime columns. A session
    # loaded in a later request can therefore contain a naive UTC timestamp.
    if expires_at.tzinfo is None:
        expires_at = expires_at.replace(tzinfo=timezone.utc)
    max_age = max(0, int((expires_at - datetime.now(timezone.utc)).total_seconds()))
    response.set_cookie(
        key=name,
        value=value,
        max_age=max_age,
        expires=max_age,
        path="/",
        secure=settings.ENVIRONMENT.casefold() == "production",
        httponly=httponly,
        samesite="lax",
    )


def set_admin_cookies(response: Response, session_secret: str, csrf_secret: str, expires_at: datetime) -> None:
    _set_session_cookie(response, session_secret, expires_at, settings.ADMIN_SESSION_COOKIE, httponly=True)
    _set_session_cookie(response, csrf_secret, expires_at, settings.ADMIN_CSRF_COOKIE, httponly=False)


def clear_admin_cookies(response: Response) -> None:
    for name in (settings.ADMIN_SESSION_COOKIE, settings.ADMIN_CSRF_COOKIE):
        response.delete_cookie(
            key=name,
            path="/",
            secure=settings.ENVIRONMENT.casefold() == "production",
            httponly=name == settings.ADMIN_SESSION_COOKIE,
            samesite="lax",
        )
