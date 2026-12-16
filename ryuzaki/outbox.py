"""Bounded persisted reports with retry/backoff; never discard undelivered reports."""
import json
import threading
from fastapi import HTTPException
from watari_common.common import DB, canonical, now

class ReportOutbox:
    def __init__(self,path,light,table="pending_reports",max_pending=5000):
        if table not in ("pending_reports","agent_pending_reports"):
            raise ValueError("invalid table")
        self.table=table
        self.light=light
        self.max_pending=max_pending
        self.lock=threading.Lock()
        self.db=DB(path,f"""CREATE TABLE IF NOT EXISTS {table}(
            event_id TEXT PRIMARY KEY,payload TEXT NOT NULL,delivered INTEGER NOT NULL DEFAULT 0);""")
        with self.db.tx() as c:
            c.execute("BEGIN IMMEDIATE")
            columns={row[1] for row in c.execute(f"PRAGMA table_info({table})")}
            for name,decl in (("created_at","INTEGER NOT NULL DEFAULT 0"),("attempts","INTEGER NOT NULL DEFAULT 0"),("next_attempt_at","INTEGER NOT NULL DEFAULT 0"),("delivered_at","INTEGER")):
                if name not in columns:
                    c.execute(f"ALTER TABLE {table} ADD COLUMN {name} {decl}")

    def enqueue(self,event):
        payload=canonical(event)
        if len(payload)>8192:
            raise HTTPException(422,"oversized report")
        with self.db.tx() as c:
            c.execute("BEGIN IMMEDIATE")
            old=c.execute(f"SELECT payload FROM {self.table} WHERE event_id=?",(event["event_id"],)).fetchone()
            if old:
                if old[0]!=payload:
                    raise HTTPException(409,"report payload conflict")
                return
            if c.execute(f"SELECT count(*) FROM {self.table} WHERE delivered=0").fetchone()[0]>=self.max_pending:
                raise HTTPException(503,"report queue full; undelivered records retained")
            c.execute(f"INSERT INTO {self.table}(event_id,payload,created_at) VALUES(?,?,?)",(event["event_id"],payload,now()))

    def pending(self):
        return self.db.one(f"SELECT count(*) AS n FROM {self.table} WHERE delivered=0")["n"]

    def flush(self):
        with self.lock:
            t=now()
            with self.db.tx() as c:
                # Only prune confirmed delivered records; old schema records retain an audit until migration timestamp.
                c.execute(f"UPDATE {self.table} SET delivered_at=? WHERE delivered=1 AND delivered_at IS NULL",(t,))
                c.execute(f"DELETE FROM {self.table} WHERE delivered=1 AND delivered_at<?",(t-7*86400,))
                c.execute(f"DELETE FROM {self.table} WHERE delivered=1 AND event_id NOT IN (SELECT event_id FROM {self.table} WHERE delivered=1 ORDER BY delivered_at DESC LIMIT 10000)")
            results={}
            for p in self.db.all(f"SELECT * FROM {self.table} WHERE delivered=0 AND next_attempt_at<=? ORDER BY next_attempt_at,created_at LIMIT 50",(t,)):
                try:
                    result=self.light.call("POST","/reports",json.loads(p["payload"]))
                except HTTPException:
                    attempts=p["attempts"]+1
                    delay=0 if attempts==1 else min(300,2**min(attempts,8))
                    with self.db.tx() as c:
                        c.execute(f"UPDATE {self.table} SET attempts=?,next_attempt_at=? WHERE event_id=?",(attempts,now()+delay,p["event_id"]))
                    continue
                with self.db.tx() as c:
                    c.execute(f"UPDATE {self.table} SET delivered=1,delivered_at=? WHERE event_id=?",(now(),p["event_id"]))
                results[p["event_id"]]=result
            return results
