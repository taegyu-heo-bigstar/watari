"""Deterministic limited monitoring; anomalies are not proof of intrusion."""
import threading
from fastapi import HTTPException
from watari_common.common import digest, now
from .outbox import ReportOutbox
from .rotation import Rotation

class RuleDetector:
    def __init__(self,path,runtime,light,memory_limit=None,cpu_limit=None):
        self.outbox=ReportOutbox(path,light)
        self.db=self.outbox.db
        self.runtime=runtime
        self.light=light
        self.lock=threading.Lock()
        self.rotation=Rotation()
        self.memory_limit=memory_limit
        self.cpu_limit=cpu_limit

    def report(self,row,rule,evidence):
        event={"event_id":digest(["ryuzaki-rule",row["docker_id"],rule,evidence,now()//300]),
               "target_id":row["service_id"],"docker_id":row["docker_id"],
               "severity":"medium","evidence":evidence,
               "uncertainty":"May be an ordinary operational failure; investigate."}
        self.outbox.enqueue(event)

    def poll(self):
        if not self.lock.acquire(blocking=False):
            raise HTTPException(409,"rule scan already running")
        try:
            sent=self.flush()
            rows=self.runtime.call("GET","/instances")
            for row in rows:
                if row["quarantined"]: continue
                state=row["actual"]
                status=state.get("status","unknown")
                if status in ("dead","restarting","unknown"):
                    self.report(row,"status",f"Observed status: {status}")
                if state.get("health")=="unhealthy":
                    self.report(row,"health","Observed unhealthy Docker health")
                if state.get("restart_policy","no")!="no":
                    self.report(row,"restart-policy","Managed restart policy changed")
            # Only fetch resource telemetry if explicitly configured, in a rotating bounded batch.
            if self.memory_limit or self.cpu_limit:
                for row in self.rotation.select(rows):
                    try:
                        sample=self.runtime.call("GET","/observations/"+row["service_id"])
                    except HTTPException:
                        continue
                    for k,limit in (("memory_bytes",self.memory_limit),("cpu_percent",self.cpu_limit)):
                        if limit and isinstance(sample.get(k),(int,float)) and sample[k]>limit:
                            self.report(row,k,f"Configured {k} limit exceeded")
            return {"ok":True,"delivered":sent+self.flush(),"pending":self.outbox.pending()}
        finally:
            self.lock.release()

    def flush(self):
        return len(self.outbox.flush())
