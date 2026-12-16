"""Light SQLite schema and atomic, idempotent migration from legacy tables."""
import json
from watari_common.common import DB

SCHEMA = """
CREATE TABLE IF NOT EXISTS cases(
 case_id TEXT PRIMARY KEY,target_id TEXT NOT NULL,docker_id TEXT NOT NULL,
 state TEXT NOT NULL,opened_at INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS reports(
 report_id TEXT PRIMARY KEY,case_id TEXT NOT NULL REFERENCES cases(case_id),
 source TEXT NOT NULL,fingerprint TEXT NOT NULL,payload TEXT NOT NULL,received_at INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS policy_versions(
 policy_version INTEGER PRIMARY KEY, body TEXT NOT NULL, created_by TEXT NOT NULL,
 reason TEXT NOT NULL, created_at INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS death_note(
 entry_id TEXT PRIMARY KEY,case_id TEXT NOT NULL REFERENCES cases(case_id),
 command_id TEXT UNIQUE NOT NULL,written_by TEXT,approved_by TEXT,
 victim_id TEXT NOT NULL,victim_docker_id TEXT NOT NULL,
 operation TEXT NOT NULL CHECK(operation IN ('quarantine','disconnect','release')),
 reason TEXT,cause_of_death TEXT DEFAULT 'heart_attack',
 scope TEXT NOT NULL,approval TEXT NOT NULL,claim TEXT,result TEXT,
 written_at INTEGER NOT NULL,approved_at INTEGER,executed_at INTEGER,death_at INTEGER,
 CHECK(operation!='release' OR (cause_of_death IS NULL AND death_at IS NULL)));
CREATE TABLE IF NOT EXISTS death_note_policy(
 entry_id TEXT PRIMARY KEY REFERENCES death_note(entry_id),
 policy_version INTEGER NOT NULL REFERENCES policy_versions(policy_version), snapshot TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS case_closures(
 case_id TEXT PRIMARY KEY REFERENCES cases(case_id), actor TEXT NOT NULL, reason TEXT NOT NULL, closed_at INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS decision_audit(
 id INTEGER PRIMARY KEY, entry_id TEXT NOT NULL REFERENCES death_note(entry_id), actor TEXT NOT NULL,
 decision TEXT NOT NULL, at INTEGER NOT NULL);
"""

def initialize(path):
    db=DB(path,"")
    with db.tx() as c:
        c.execute("BEGIN IMMEDIATE")
        names={r[0] for r in c.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        old={"incidents","threats","actions"}
        new={"cases","reports","death_note"}
        if names & old and (not old <= names or names & new):
            raise RuntimeError("ambiguous legacy Light schema; restore backup before migration")
        if names & new and not new <= names:
            raise RuntimeError("incomplete Light schema")
        # executescript would implicitly commit; execute each DDL inside this transaction.
        for stmt in SCHEMA.split(";"):
            if stmt.strip():
                c.execute(stmt)
        if old <= names:
            c.execute("INSERT INTO cases SELECT id,target_id,docker_id,state,opened_at FROM incidents")
            c.execute("INSERT INTO reports SELECT event_id,incident_id,source,fingerprint,payload,received_at FROM threats")
            for row in c.execute("SELECT a.*,i.target_id,i.docker_id FROM actions a JOIN incidents i ON a.incident_id=i.id").fetchall():
                scope=json.loads(row["scope"])
                claim=json.loads(row["claim"]) if row["claim"] else {}
                c.execute("""INSERT INTO death_note(
                    entry_id,case_id,command_id,written_by,approved_by,victim_id,victim_docker_id,
                    operation,reason,cause_of_death,scope,approval,claim,result,written_at,approved_at,executed_at,death_at)
                    VALUES(?,?,?,NULL,?,?,?,?,?,NULL,?,?,?,?,?,?,NULL,NULL)""",
                    (row["action_id"],row["incident_id"],row["command_id"],claim.get("approver"),
                     scope.get("target_id",row["target_id"]),scope.get("docker_id",row["docker_id"]),
                     row["operation"],scope.get("reason") or scope.get("recovery_reason"),
                     row["scope"],row["approval"],row["claim"],row["result"],row["created_at"],claim.get("approved_at")))
            for before,after in (("incidents","cases"),("threats","reports"),("actions","death_note")):
                if c.execute("SELECT count(*) FROM "+before).fetchone()[0]!=c.execute("SELECT count(*) FROM "+after).fetchone()[0]:
                    raise RuntimeError("Light migration row count mismatch")
            for name in ("actions","threats","incidents"):
                c.execute("DROP TABLE "+name)
        if c.execute("PRAGMA foreign_key_check").fetchone():
            raise RuntimeError("Light foreign key check failed")
        c.execute("INSERT OR IGNORE INTO policy_versions VALUES(1,?,?,?,?)",
                  (json.dumps({"allowed_operations":["quarantine","disconnect","release"],"approval_seconds":300}),"system","baseline policy",0))
        c.execute("PRAGMA user_version=3")
    return db
