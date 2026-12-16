import json
import sqlite3
import pytest
from light.storage import initialize

LEGACY = """
CREATE TABLE incidents(id TEXT PRIMARY KEY,target_id TEXT NOT NULL,docker_id TEXT NOT NULL,state TEXT NOT NULL,opened_at INTEGER NOT NULL);
CREATE TABLE threats(event_id TEXT PRIMARY KEY,incident_id TEXT NOT NULL REFERENCES incidents(id),source TEXT NOT NULL,fingerprint TEXT NOT NULL,payload TEXT NOT NULL,received_at INTEGER NOT NULL);
CREATE TABLE actions(action_id TEXT PRIMARY KEY,incident_id TEXT NOT NULL REFERENCES incidents(id),command_id TEXT UNIQUE NOT NULL,operation TEXT NOT NULL,scope TEXT NOT NULL,approval TEXT NOT NULL,claim TEXT,result TEXT,created_at INTEGER NOT NULL);
"""

def test_legacy_light_migration(tmp_path):
    path=tmp_path/"light.db"
    claim=json.dumps({"approver":"light-admin","approved_at":12,"signature":"fixture"})
    scope=json.dumps({"target_id":"r","docker_id":"docker-id","recovery_reason":"fixture"})
    result=json.dumps({"status":"SUCCEEDED","result":{"status":"exited"}})
    with sqlite3.connect(path) as c:
        c.executescript(LEGACY)
        c.execute("INSERT INTO incidents VALUES('case','r','docker-id','CONTAINED',10)")
        c.execute("INSERT INTO threats VALUES('event','case','core','fp','{}',11)")
        c.execute("INSERT INTO actions VALUES('action','case','cmd','quarantine',?,'APPROVED',?,?,12)",(scope,claim,result))
    db=initialize(path)
    assert db.one("SELECT * FROM cases")["case_id"]=="case"
    assert db.one("SELECT * FROM reports")["source"]=="core"
    row=db.one("SELECT * FROM death_note")
    assert row["entry_id"]=="action" and row["command_id"]=="cmd"
    assert row["claim"]==claim and row["scope"]==scope and row["result"]==result
    assert row["approved_by"]=="light-admin" and row["approved_at"]==12
    assert row["cause_of_death"] is None and row["death_at"] is None
    assert row["written_by"] is None and row["executed_at"] is None
    assert {r["name"] for r in db.all("SELECT name FROM sqlite_master WHERE type='table'")}=={"cases","reports","death_note","policy_versions","case_closures","death_note_policy","decision_audit"}
    assert initialize(path).all("SELECT * FROM death_note")==[row]
    with db.tx() as c:
        assert c.execute("PRAGMA foreign_key_check").fetchall()==[]

def test_migration_rolls_back_if_invalid_legacy_payload(tmp_path):
    path=tmp_path/"light.db"
    with sqlite3.connect(path) as c:
        c.executescript(LEGACY)
        c.execute("INSERT INTO incidents VALUES('case','r','docker-id','OPEN',10)")
        c.execute("INSERT INTO actions VALUES('action','case','cmd','quarantine','bad-json','PENDING',NULL,NULL,12)")
    with pytest.raises(ValueError):
        initialize(path)
    with sqlite3.connect(path) as c:
        assert c.execute("SELECT count(*) FROM actions").fetchone()[0]==1
        assert {r[0] for r in c.execute("SELECT name FROM sqlite_master WHERE type='table'")}=={"incidents","threats","actions"}
