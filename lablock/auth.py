"""Loopback-only demo credentials and session handling."""

import hashlib
import hmac
import json
import os
import secrets
import stat
import tempfile
import threading
import time
from collections import deque
from http.cookies import CookieError, SimpleCookie
from pathlib import Path

DEMO_USERS = ("student-ada", "student-ben", "supervisor-lee", "admin-rio")
COOKIE_NAME = "lablock_session"
SESSION_TTL = 8 * 60 * 60


def _read_credentials(path):
    descriptor = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    with os.fdopen(descriptor, encoding="utf-8") as source:
        info = os.fstat(source.fileno())
        if not stat.S_ISREG(info.st_mode) or info.st_uid != os.getuid() or info.st_mode & 0o077:
            raise PermissionError("Demo credentials must be owner-only")
        credentials = json.load(source)
    if type(credentials) is not dict or set(credentials) != set(DEMO_USERS) or any(
        type(value) is not str or len(value) < 24 for value in credentials.values()
    ):
        raise ValueError("Invalid local demo credentials file")
    return credentials


def credentials_file():
    path = Path(os.environ.get("LABLOCK_LOCAL_CREDENTIALS", ".lablock/local-credentials.json"))
    if not path.exists():
        path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        descriptor, temporary_path = tempfile.mkstemp(dir=path.parent)
        try:
            with os.fdopen(descriptor, "w", encoding="utf-8") as target:
                json.dump({actor: secrets.token_urlsafe(24) for actor in DEMO_USERS}, target, indent=2)
                target.write("\n")
            try:
                os.link(temporary_path, path)
            except FileExistsError:
                pass
        finally:
            os.unlink(temporary_path)
    return path


def _password_digest(password, salt):
    return hashlib.scrypt(password.encode(), salt=salt, n=2**14, r=8, p=1)


class LocalSessions:
    def __init__(self, path):
        self.salt = secrets.token_bytes(32)
        self.passwords = {
            actor: _password_digest(password, self.salt)
            for actor, password in _read_credentials(path).items()
        }
        self.invalid = secrets.token_bytes(64)
        self.sessions = {}
        self.attempts = deque()
        self.lock = threading.Lock()

    def login(self, actor, password):
        now = time.monotonic()
        with self.lock:
            while self.attempts and self.attempts[0] <= now - 60:
                self.attempts.popleft()
            if len(self.attempts) >= 30:
                return 429, None
            self.attempts.append(now)
        matches = hmac.compare_digest(
            self.passwords.get(actor, self.invalid),
            _password_digest(password, self.salt),
        )
        if not matches:
            return 401, None
        token = secrets.token_urlsafe(32)
        with self.lock:
            self.sessions = {
                key: value for key, value in self.sessions.items() if value[1] > now
            }
            self.sessions[token] = (actor, now + SESSION_TTL)
        return 200, token

    def resolve(self, token):
        with self.lock:
            session = self.sessions.get(token)
            if session and session[1] > time.monotonic():
                return session[0]
            self.sessions.pop(token, None)
        return None

    def logout(self, token):
        with self.lock:
            self.sessions.pop(token, None)


def cookie_token(header):
    try:
        cookies = SimpleCookie(header or "")
    except CookieError:
        return None
    cookie = cookies.get(COOKIE_NAME)
    return cookie.value if cookie else None


def session_cookie(token):
    ttl = SESSION_TTL if token else 0
    return f"{COOKIE_NAME}={token or ''}; Max-Age={ttl}; Path=/api; HttpOnly; SameSite=Strict"
