"""Bounded provider adapters. Models choose labels, never URLs, commands or arguments."""
import ipaddress
import json
import os
import re
from datetime import datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation
from urllib.parse import urlsplit

import httpx
from fastapi import HTTPException

from .common import DB, canonical, now


KST = timezone(timedelta(hours=9))
TASKS = {
    "investigate": (
        "Classify the supplied service telemetry. Observe to request one more read-only "
        "sample, report a suspected anomaly, or finish when no further investigation is needed.",
        {"action": ("observe", "report", "finish")}),
    "review": (
        "Prioritize routine maintenance from aggregated inventory health and public advisory "
        "changes. A public bulletin alone does not establish exposure or compromise.",
        {"priority": ("routine", "review", "urgent"),
         "focus": ("inventory", "advisories", "service_health", "none")}),
    "advise": (
        "Advise an operator using only this incident summary. Consider uncertainty and disruption. "
        "Do not presume intrusion. You cannot authorize or run operations.",
        {"priority": ("routine", "review", "urgent"),
         "recommendation": ("monitor", "request_evidence", "review_maintenance", "operator_review"),
         "impact": ("unknown", "limited", "potentially_shared")}),
}
SCHEMA = """
CREATE TABLE IF NOT EXISTS llm_usage(
 day TEXT, role TEXT, calls INTEGER NOT NULL, reserved_micros INTEGER NOT NULL,
 PRIMARY KEY(day,role));
"""


def local_url(url):
    parsed = urlsplit(url)
    if (parsed.scheme != "http" or parsed.username or parsed.password or parsed.query
            or parsed.fragment or parsed.path not in ("", "/")):
        raise ValueError("use a private local HTTP model endpoint")
    host = parsed.hostname or ""
    try:
        addr = ipaddress.ip_address(host)
        private = addr.is_private or addr.is_loopback
    except ValueError:
        private = host in ("ollama", "localhost", "host.docker.internal")
    if not private:
        raise ValueError("private local model endpoint required")
    return url.rstrip("/")


def micros(value):
    try:
        amount = Decimal(value) * 1_000_000
        if not amount.is_finite() or not 0 < amount <= 10**12 or int(amount) != amount:
            raise ValueError
        return int(amount)
    except (ValueError, InvalidOperation):
        raise ValueError("invalid USD limit, specify positive amounts to six decimal places") from None


def kst_day():
    return datetime.fromtimestamp(now(), KST).date().isoformat()


def safe_telemetry(row):
    def choice(key, allowed):
        value = row.get(key)
        return value if value in allowed else "unknown"

    safe = {"status": choice("status", ("running", "restarting", "exited", "created", "dead", "paused")),
            "health": choice("health", ("healthy", "unhealthy", "starting", "none"))}
    for key in ("process_count", "memory_bytes", "cpu_percent"):
        n = row.get(key)
        if type(n) in (int, float) and 0 <= n <= 2**60:
            safe[key] = n
    return safe


def read_json(response, limit):
    response.raise_for_status()
    content = bytearray()
    for chunk in response.iter_bytes(chunk_size=16384):
        content.extend(chunk)
        if len(content) > limit:
            raise ValueError("response exceeds limit")
    return json.loads(content)


class Provider:
    def __init__(self, name, model, *, key="", url="", role="RYUZAKI", path=None,
                 timeout=30, budget="1.00", reserve="0.05", max_calls=100, transport=None):
        if name not in ("openai", "gemini", "ollama") or role not in ("RYUZAKI", "LIGHT"):
            raise ValueError("unsupported LLM configuration")
        if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.:/-]{0,127}", model) or ".." in model:
            raise ValueError("invalid model identifier")
        if name == "gemini" and ("/" in model or ":" in model):
            raise ValueError("use the Gemini model ID without a URL or prefix")
        if not 1 <= timeout <= 60 or not 1 <= max_calls <= 10000:
            raise ValueError("invalid LLM timeout or daily call limit")
        if name != "ollama" and (not key.strip() or not path):
            raise ValueError("cloud LLM requires a key and persistent budget ledger")
        self.name, self.model, self.role = name, model, role
        self.timeout, self.transport = timeout, transport
        self._key = key
        self.url = local_url(url) if name == "ollama" else None
        self.db = DB(path, SCHEMA) if path else None
        # Each isolated service may reserve at most half the deployment budget.
        self.limit = micros(budget) // 2
        self.cost = 0 if self.url else micros(reserve)
        self.max_calls = max_calls

    def usage(self):
        day = kst_day()
        row = self.db.one("SELECT calls,reserved_micros FROM llm_usage WHERE day=? AND role=?",
                          (day, self.role)) if self.db else None
        return {"provider": self.name, "model": self.model, "day_kst": day,
                "daily_calls": self.max_calls, "limit_micros": self.limit,
                **(row or {"calls": 0, "reserved_micros": 0})}

    def reserve(self):
        if not self.db:
            return
        day = kst_day()
        with self.db.tx() as c:
            c.execute("BEGIN IMMEDIATE")
            c.execute("INSERT OR IGNORE INTO llm_usage VALUES(?,?,0,0)", (day, self.role))
            if not c.execute("""UPDATE llm_usage SET calls=calls+1,reserved_micros=reserved_micros+?
                              WHERE day=? AND role=? AND calls<? AND reserved_micros+?<=?""",
                             (self.cost, day, self.role, self.max_calls, self.cost, self.limit)).rowcount:
                raise HTTPException(429, "daily model allowance exhausted")

    def request(self, prompt, schema):
        if self.name == "openai":
            return ("https://api.openai.com/v1/chat/completions",
                    {"Authorization": "Bearer " + self._key},
                    {"model": self.model, "store": False, "max_completion_tokens": 512,
                     "messages": [{"role": "user", "content": prompt}],
                     "response_format": {"type": "json_schema", "json_schema": {
                         "name": "assessment", "strict": True, "schema": schema}}})
        if self.name == "gemini":
            return ("https://generativelanguage.googleapis.com/v1beta/models/" + self.model + ":generateContent",
                    {"x-goog-api-key": self._key},
                    {"contents": [{"parts": [{"text": prompt}]}],
                     "generationConfig": {"responseMimeType": "application/json",
                                          "responseJsonSchema": schema, "maxOutputTokens": 512}})
        return (self.url + "/api/generate", {},
                {"model": self.model, "stream": False, "format": schema, "prompt": prompt,
                 "options": {"temperature": 0, "num_predict": 128}})

    def complete(self, task, facts):
        instruction, fields = TASKS[task]
        schema = {"type": "object", "additionalProperties": False, "required": list(fields),
                  "properties": {k: {"type": "string", "enum": list(v)} for k, v in fields.items()}}
        prompt = instruction + " Respond only with a JSON object. Data: " + canonical(facts)
        if len(prompt.encode()) > 4096:
            raise HTTPException(422, "model input too large")
        url, headers, body = self.request(prompt, schema)
        self.reserve()
        try:
            with httpx.Client(transport=self.transport, timeout=self.timeout, follow_redirects=False,
                              trust_env=False) as client:
                with client.stream("POST", url, headers=headers, json=body) as response:
                    data = read_json(response, 65536)
            if self.name == "openai":
                text = data["choices"][0]["message"]["content"]
            elif self.name == "gemini":
                text = data["candidates"][0]["content"]["parts"][0]["text"]
            else:
                text = data["response"]
            value = json.loads(text)
            if (not isinstance(value, dict) or value.keys() != fields.keys()
                    or any(value[k] not in allowed for k, allowed in fields.items())):
                raise ValueError
            return value
        except (httpx.HTTPError, ValueError, KeyError, TypeError, IndexError, RecursionError):
            raise HTTPException(503, "model unavailable or invalid response") from None

    def __call__(self, state, observations):
        facts = {**safe_telemetry(state["actual"]),
                 "observations": [safe_telemetry(o) for o in observations[-3:]]}
        return self.complete("investigate", facts)["action"]


def configured(role, path):
    prefix = role + "_LLM_"
    legacy = os.getenv("RYUZAKI_LOCAL_LLM_URL") if role == "RYUZAKI" else None
    name = (os.getenv(prefix + "PROVIDER") or ("ollama" if legacy else "heuristic")).lower()
    if name == "heuristic":
        return None
    model = os.getenv(prefix + "MODEL") or (os.getenv("RYUZAKI_LOCAL_LLM_MODEL") if legacy and name == "ollama" else "")
    return Provider(name, model or "", role=role, path=path, key=os.getenv(prefix + "API_KEY", ""),
                    url=os.getenv(prefix + "URL") or legacy or "http://ollama:11434",
                    timeout=int(os.getenv("LLM_TIMEOUT_SECONDS", "30")),
                    max_calls=int(os.getenv("LLM_MAX_DAILY_CALLS", "100")),
                    budget=os.getenv("LLM_DAILY_BUDGET_USD", "1.00"),
                    reserve=os.getenv(prefix + "RESERVE_USD", "0.05"))
