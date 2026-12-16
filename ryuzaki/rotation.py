"""Cursor-based bounded scanning without permanent first-N starvation."""
from bisect import bisect
import threading

class Rotation:
    def __init__(self,limit=20):
        if limit<1:
            raise ValueError
        self.limit=limit
        self.cursor=""
        self.lock=threading.Lock()

    def select(self,rows):
        with self.lock:
            ordered=sorted((r for r in rows if not r["quarantined"]),key=lambda r:r["service_id"])
            if not ordered:
                self.cursor=""
                return []
            keys=[r["service_id"] for r in ordered]
            offset=bisect(keys,self.cursor)%len(ordered)
            out=(ordered[offset:]+ordered[:offset])[:self.limit]
            self.cursor=out[-1]["service_id"]
            return out
