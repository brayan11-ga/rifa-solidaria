from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from fastapi.security import OAuth2PasswordRequestForm
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.dependencies import clear_admin_cookies, get_current_admin_user, set_admin_cookies
from app.core.security import create_session_secret, hash_session_secret, verify_password
from app.db.session import get_db
from app.models.admin_session import AdminSession
from app.models.admin_user import AdminUser
from app.models.audit_log import AuditLog
from app.schemas.schemas import AdminUserResponse


router = APIRouter()


@router.post("/login", response_model=AdminUserResponse)
def login(
    request: Request,
    response: Response,
    db: Session = Depends(get_db),
    form_data: OAuth2PasswordRequestForm = Depends(),
):
    origin = request.headers.get("origin")
    if origin and origin.rstrip("/") not in settings.cors_origins:
        raise HTTPException(status_code=403, detail="Origen no permitido.")

    email = form_data.username.strip().lower()
    user = db.query(AdminUser).filter(AdminUser.email == email).first()
    if not user or not verify_password(form_data.password, user.password_hash):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Correo o contraseña incorrectos.")
    if not user.is_active or user.role not in {"ADMIN", "SUPER_ADMIN"}:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="La cuenta está inactiva.")

    now = datetime.now(timezone.utc)
    session_secret = create_session_secret()
    csrf_secret = create_session_secret()
    expires_at = now + timedelta(days=settings.ADMIN_SESSION_DAYS)
    admin_session = AdminSession(
        admin_id=user.id,
        token_hash=hash_session_secret(session_secret),
        csrf_token_hash=hash_session_secret(csrf_secret),
        created_at=now,
        last_seen_at=now,
        expires_at=expires_at,
    )
    user.last_login_at = now
    db.add(admin_session)
    db.add(AuditLog(admin_id=user.id, action="LOGIN", entity_type="ADMIN_USER", entity_id=user.id))
    db.commit()
    db.refresh(user)
    set_admin_cookies(response, session_secret, csrf_secret, expires_at)
    return user


@router.get("/me", response_model=AdminUserResponse)
def get_me(current_user: AdminUser = Depends(get_current_admin_user)):
    return current_user


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT)
def logout(
    request: Request,
    db: Session = Depends(get_db),
    current_user: AdminUser = Depends(get_current_admin_user),
):
    session_secret = request.cookies.get(settings.ADMIN_SESSION_COOKIE, "")
    admin_session = db.query(AdminSession).filter(
        AdminSession.token_hash == hash_session_secret(session_secret)
    ).first()
    if admin_session and admin_session.revoked_at is None:
        admin_session.revoked_at = datetime.now(timezone.utc)
        db.add(AuditLog(admin_id=current_user.id, action="LOGOUT", entity_type="ADMIN_SESSION", entity_id=admin_session.id))
        db.commit()
    # Return only deletion cookies, without the dependency's renewal cookies.
    response = Response(status_code=status.HTTP_204_NO_CONTENT)
    clear_admin_cookies(response)
    return response
