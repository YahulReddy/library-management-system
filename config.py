import os
import secrets
import warnings

def _normalize_database_url(url):
    if url and url.startswith('postgres://'):
        return url.replace('postgres://', 'postgresql://', 1)
    return url

def _get_secret_key():
    key = os.environ.get('SECRET_KEY')
    if key:
        return key
    warnings.warn(
        "SECRET_KEY environment variable is not set; using a temporary random key. "
        "Set SECRET_KEY in production so sessions remain valid across restarts/workers.",
        RuntimeWarning,
    )
    return secrets.token_hex(32)

class Config:
    SECRET_KEY = _get_secret_key()
    SQLALCHEMY_DATABASE_URI = _normalize_database_url(os.environ.get('DATABASE_URL')) or 'sqlite:///library.db'
    SQLALCHEMY_TRACK_MODIFICATIONS = False
    SESSION_COOKIE_HTTPONLY = True
    SESSION_COOKIE_SAMESITE = 'Lax'
    SESSION_COOKIE_SECURE = (
        os.environ.get('RENDER', '').lower() == 'true'
        or os.environ.get('SESSION_COOKIE_SECURE', '').lower() == 'true'
    )
    CSRF_ENABLED = True
    MAX_LOGIN_ATTEMPTS = int(os.environ.get('MAX_LOGIN_ATTEMPTS', '5'))
    LOGIN_LOCKOUT_SECONDS = int(os.environ.get('LOGIN_LOCKOUT_SECONDS', '300'))
