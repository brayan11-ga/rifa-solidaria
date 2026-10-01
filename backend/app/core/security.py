import hashlib
import hmac
import secrets
import bcrypt
from app.core.config import settings

def verify_password(plain_password: str, hashed_password: str) -> bool:
    try:
        return bcrypt.checkpw(plain_password.encode("utf-8"), hashed_password.encode("utf-8"))
    except (ValueError, TypeError):
        return False

def get_password_hash(password: str) -> str:
    if not 12 <= len(password.encode("utf-8")) <= 72:
        raise ValueError("Admin passwords must contain 12 to 72 UTF-8 bytes")
    salt = bcrypt.gensalt()
    return bcrypt.hashpw(password.encode("utf-8"), salt).decode("utf-8")

def create_session_secret() -> str:
    return secrets.token_urlsafe(48)


def hash_session_secret(secret: str) -> str:
    return hmac.new(settings.SECRET_KEY.encode("utf-8"), secret.encode("utf-8"), hashlib.sha256).hexdigest()
