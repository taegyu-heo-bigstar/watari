import hashlib
import hmac
import json
import os
import re
import sqlite3
import time
from contextlib import contextmanager
from pathlib import Path

import httpx
from fastapi import HTTPException, Request

ID = re.compile(r"^[a-zA-Z0-9][a-zA-Z0-9_.-]{0,127}$")


def ident(value):
    if not isinstance(value, str) or not ID.fullmatch(value):
        raise HTTPException(422, "invalid identifier")
    return value


def canonical(obj):
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def digest(obj):
    return hashlib.sha256(canonical(obj).encode()).hexdigest()


def sign(obj, key):
    return hmac.new(key.encode(), canonical(obj).encode(), hashlib.sha256).hexdigest()


def env_secret(name):
    value = os.environ.get(name, "")
    if len(value) < 32:
        raise RuntimeError(f"{name} must contain at least 32 characters")
    return value


def authorize(request: Request, tokens, allowed):
    auth = request.headers.get("authorization", "")
    for role in allowed:
        token = tokens.get(role)
        if token and hmac.compare_digest(auth, "Bearer " + token):
            return role
    raise HTTPException(403, "forbidden")


class DB:
    def __init__(self, path, schema):
        self.path = str(path)
        Path(path).parent.mkdir(parents=True, exist_ok=True)
        with self.tx() as conn:
            conn.executescript(schema)

    @contextmanager
    def tx(self):
        conn = sqlite3.connect(self.path, timeout=5)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys=ON")
        try:
            yield conn
            conn.commit()
        except BaseException:
            conn.rollback()
            raise
        finally:
            conn.close()

    def one(self, sql, args=()):
        with self.tx() as c:
            row = c.execute(sql, args).fetchone()
            return dict(row) if row else None

    def all(self, sql, args=()):
        with self.tx() as c:
            return [dict(r) for r in c.execute(sql, args)]


class Client:
    def __init__(self, url, token, transport=None):
        self.url = url.rstrip("/")
        self.token = token
        self.transport = transport

    def call(self, method, path, body=None):
        try:
            with httpx.Client(timeout=3 if path=="/readiness" else 60, transport=self.transport, trust_env=False) as client:
                resp = client.request(method, self.url+path, json=body,
                                      headers={"Authorization": "Bearer "+self.token})
            if resp.status_code >= 400:
                raise HTTPException(resp.status_code, "upstream rejected request")
            return resp.json()
        except httpx.RequestError:
            raise HTTPException(503, "upstream unavailable")


def redact(value):
    # Conservative: only structured observations are exposed; do not pass raw logs.
    text = str(value)
    text = re.sub(r"(?i)(bearer\s+|password\s*[=:]\s*|token\s*[=:]\s*|api[_-]?key\s*[=:]\s*)[^\s,;]+", r"\1[REDACTED]", text)
    text = re.sub(r"://[^/\s@]+@", "://[REDACTED]@", text)
    return text[:2048]


def now():
    return int(time.time())
