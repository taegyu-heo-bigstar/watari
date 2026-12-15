"""Deterministic threat detection, independent of the agent and model."""
import json
import threading
from fastapi import HTTPException
from watari_common.common import DB, canonical, digest, now

SCHEMA = """
CREATE TABLE IF NOT EXISTS pending_reports(
 event_id TEXT PRIMARY KEY, payload TEXT NOT NULL,
 delivered INTEGER NOT NULL DEFAULT 0);
"""

class RuleDetector:
    def __init__(self,path,runtime,light):
        self.db=DB(path,SCHEMA)
        self.runtime=runtime
        self.light=light
        self.lock=threading.Lock()

    def poll(self):
        # Do not let simultaneous manual and periodic cycles race.
        if not self.lock.acquire(blocking=False):
            raise HTTPException(409,"rule scan already running")
        try:
            # Drain previously collected reports even if new observations fail.
            sent=self.flush()
            rows=self.runtime.call("GET","/instances")
            for row in rows:
                if row["quarantined"]:
                    continue
                status=row["actual"]["status"]
                if status not in ("dead","restarting","unknown"):
                    continue
                event={"event_id":digest(["ryuzaki-rule",row["docker_id"],status,now()//300]),
                       "target_id":row["service_id"],"docker_id":row["docker_id"],
                       "severity":"medium","evidence":f"Observed status: {status}",
                       "uncertainty":"May be an ordinary operational failure; investigate."}
                with self.db.tx() as c:
                    c.execute("INSERT OR IGNORE INTO pending_reports(event_id,payload) VALUES(?,?)",
                              (event["event_id"],canonical(event)))
            return {"ok":True,"delivered":sent+self.flush(),
                    "pending":self.db.one("SELECT count(*) AS n FROM pending_reports WHERE delivered=0")["n"]}
        finally:
            self.lock.release()

    def flush(self):
        sent=0
        for p in self.db.all("SELECT * FROM pending_reports WHERE delivered=0 LIMIT 50"):
            try:
                self.light.call("POST","/reports",json.loads(p["payload"]))
            except HTTPException:
                continue
            with self.db.tx() as c:
                c.execute("UPDATE pending_reports SET delivered=1 WHERE event_id=?",(p["event_id"],))
            sent+=1
        return sent
