"""Passive bulletin and local version review. No host probing or target discovery."""
import json
import re
import ssl
import threading
from datetime import datetime, timedelta
from importlib.metadata import distributions
from uuid import uuid4

import httpx
from fastapi import HTTPException, Request

from watari_common.common import DB, authorize, canonical, digest, now
from watari_common.llm import KST, read_json
from watari_common.reviews import ReviewSummary
from watari_common.version import VERSION


FEED = "https://raw.githubusercontent.com/cisagov/kev-data/main/known_exploited_vulnerabilities.json"
SCHEMA = """
CREATE TABLE IF NOT EXISTS review_runs(
 review_id TEXT PRIMARY KEY, checked_at INTEGER, trigger TEXT, status TEXT,
 summary TEXT, changes TEXT, inventory TEXT, delivered INTEGER DEFAULT 0);
CREATE TABLE IF NOT EXISTS review_checkpoint(
 singleton INTEGER PRIMARY KEY CHECK(singleton=1), slot INTEGER,
 published TEXT, catalog TEXT, inventory_digest TEXT);
"""


def slot(stamp):
    local = datetime.fromtimestamp(stamp, KST)
    due = local.replace(hour=18 if local.hour >= 18 else 6, minute=0, second=0, microsecond=0)
    return int((due if due <= local else due - timedelta(hours=12)).timestamp())


def catalog(transport=None):
    with httpx.Client(transport=transport, timeout=15, verify=ssl.create_default_context(), follow_redirects=False) as client:
        with client.stream("GET", FEED, headers={"Accept": "application/json"}) as response:
            obj = read_json(response, 16 * 1024 * 1024)
    published = datetime.fromisoformat(obj["dateReleased"])
    if published.tzinfo is None:
        raise ValueError("invalid publication date")
    items = obj["vulnerabilities"]
    if not isinstance(items, list) or not items or len(items) != obj["count"]:
        raise ValueError("invalid bulletin count")
    entries = {}
    for item in items:
        key = item["cveID"]
        if not re.fullmatch(r"CVE-\d{4}-\d{4,}", key) or key in entries:
            raise ValueError("invalid bulletin identifier")
        entries[key] = digest(item)
    return published.isoformat(), entries


def inventory(rows):
    # Only local packaging data and Runtime's managed inventory, never arbitrary paths or commands.
    packages = {d.metadata["Name"]: d.version for d in distributions() if d.metadata.get("Name")}
    services = []
    for row in rows:
        info = row.get("software") or {}
        services.append({"service": row["service_id"], "type": row["service_type"],
                         "version": info.get("version"), "image": info.get("image_id"),
                         "revision": info.get("revision")})
    services.sort(key=lambda r: r["service"])
    return {"watari": VERSION, "ryuzaki_packages": packages, "services": services}


class SecurityReviews:
    def __init__(self, path, runtime, light, provider=None, enabled=True, fetch=catalog, clock=now):
        self.db = DB(path, SCHEMA)
        self.runtime, self.light, self.provider = runtime, light, provider
        self.routing = getattr(light,"routing",None)
        self.enabled, self.fetch, self.clock = enabled, fetch, clock
        self.lock = threading.Lock()

    def deliver(self):
        if self.routing and not self.routing.prepare(self.db, "review_runs", "checked_at", self.clock()):
            return
        for row in self.db.all("""SELECT review_id,summary FROM review_runs
                WHERE status='OK' AND delivered=0 ORDER BY rowid LIMIT 10"""):
            try:
                self.light.call("POST", "/security-reviews", json.loads(row["summary"]))
            except HTTPException:
                break
            with self.db.tx() as c:
                c.execute("UPDATE review_runs SET delivered=1 WHERE review_id=?", (row["review_id"],))

    def tick(self, manual=False):
        if not manual and not self.enabled:
            return
        if not self.lock.acquire(blocking=False):
            raise HTTPException(409, "review already in progress")
        try:
            self.deliver()
            return self.run(manual)
        finally:
            self.lock.release()

    def run(self, manual):
        stamp = self.clock()
        prev = self.db.one("SELECT * FROM review_checkpoint WHERE singleton=1") or {}
        due = slot(stamp)
        trigger = "manual" if manual else ("scheduled" if due > (prev.get("slot") or 0) else "inventory")
        rid = uuid4().hex
        try:
            rows = self.runtime.call("GET", "/instances")
            for row in rows:
                info = row.get("software") or {}
                if info.get("stale") or not info.get("version"):
                    row["software"] = self.runtime.call("GET", "/instances/" + row["service_id"] + "/version")
            local = inventory(rows)
            identity = digest(local)
            changed = bool(prev) and identity != prev["inventory_digest"]
            if trigger == "inventory" and not changed:
                return
            published, current = self.fetch()
            if prev and datetime.fromisoformat(published) < datetime.fromisoformat(prev["published"]):
                raise ValueError("catalog rollback")
        except (HTTPException, httpx.HTTPError, ValueError, KeyError, TypeError, RecursionError, OSError):
            # Failure never advances the schedule or overwrites the successful baseline.
            with self.db.tx() as c:
                c.execute("INSERT INTO review_runs(review_id,checked_at,trigger,status) VALUES(?,?,?,'FAILED')",
                          (rid, stamp, trigger))
                c.execute("""DELETE FROM review_runs WHERE status='FAILED' AND rowid NOT IN
                          (SELECT rowid FROM review_runs WHERE status='FAILED' ORDER BY rowid DESC LIMIT 100)""")
            raise HTTPException(503, "inventory or bulletin unavailable") from None

        before = json.loads(prev["catalog"]) if prev else current
        changes = {"added": sorted(current.keys() - before.keys()),
                   "updated": sorted(k for k in before.keys() & current.keys() if current[k] != before[k]),
                   "removed": sorted(before.keys() - current.keys())}
        facts = {k: len(v) for k, v in changes.items()}
        facts.update(baseline=not prev, inventory_changed=changed, registered=len(rows),
                     unknown_versions=sum((r.get("software") or {}).get("metadata_state") != "VERIFIED_METADATA"
                                          for r in rows),
                     unhealthy=sum(r["actual"].get("health") == "unhealthy"
                                   or r["actual"].get("status") in ("unknown", "dead", "restarting") for r in rows))
        focus = ("service_health" if facts["unhealthy"] else "inventory" if changed or facts["unknown_versions"]
                 else "advisories" if any(changes.values()) or not prev else "none")
        assessment = {"priority": "routine" if focus == "none" else "review", "focus": focus}
        method = "heuristic"
        if self.provider:
            try:
                recommendation = self.provider.complete("review", facts)
                # A model may raise priority but cannot erase an existing review flag.
                if focus == "none" or (recommendation["priority"] != "routine" and recommendation["focus"] != "none"):
                    assessment = recommendation
                method = self.provider.name
            except HTTPException:
                method = "fallback"
        summary = ReviewSummary(review_id=rid, checked_at=stamp, trigger=trigger, source="CISA_KEV",
                                catalog_date=published[:10], entries=len(current), method=method,
                                **facts, **assessment).model_dump()
        local_only = self.routing and self.routing.local()
        previous_slot = prev.get("slot") or 0
        with self.db.tx() as c:
            c.execute("INSERT INTO review_runs VALUES(?,?,?,'OK',?,?,?,?)",
                      (rid, stamp, trigger, canonical(summary), canonical(changes), canonical(local), 2 if local_only else 0))
            c.execute("INSERT OR REPLACE INTO review_checkpoint VALUES(1,?,?,?,?)",
                      (max(previous_slot, due), published, canonical(current), identity))
            c.execute("""DELETE FROM review_runs WHERE delivered IN (1,2) AND rowid NOT IN
                      (SELECT rowid FROM review_runs WHERE status='OK' ORDER BY rowid DESC LIMIT 180)""")
        self.deliver()
        return summary

    def routes(self, app, token):
        def check(request):
            authorize(request, {"admin": token}, ("admin",))

        @app.post("/security-reviews/run")
        def run(request: Request):
            check(request)
            return self.tick(manual=True)

        @app.get("/security-reviews")
        def history(request: Request):
            check(request)
            items = self.db.all("""SELECT review_id,checked_at,trigger,status,summary,delivered
                                 FROM review_runs ORDER BY rowid DESC LIMIT 100""")
            for item in items:
                if item["summary"]:
                    item["summary"] = json.loads(item["summary"])
            return {"enabled": self.enabled, "items": items}

        @app.get("/security-reviews/{rid}")
        def detail(rid: str, request: Request):
            check(request)
            row = self.db.one("SELECT * FROM review_runs WHERE review_id=?", (rid,))
            if not row:
                raise HTTPException(404, "review not found")
            for k in ("summary", "inventory", "changes"):
                if row[k]:
                    row[k] = json.loads(row[k])
            return row
