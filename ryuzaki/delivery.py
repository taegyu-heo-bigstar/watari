"""Optional Light routing. Delivery state 2 means local review only."""
from fastapi import HTTPException


class Routing:
    def __init__(self, runtime):
        self.runtime = runtime

    def destination(self):
        return self.runtime.call("GET", "/system/peers")

    def local(self):
        try:
            return not self.destination()["light"]
        except HTTPException:
            # Unknown intent: retain the record without trying an unconfirmed peer.
            return False

    def prepare(self, db, table, column, stamp):
        try:
            route = self.destination()
        except HTTPException:
            return False
        # Never replay old evidence as a fresh command after a configuration change.
        cutoff = max(stamp - 300, route["since"])
        with db.tx() as c:
            c.execute(f"UPDATE {table} SET delivered=2 WHERE delivered=0 AND (? OR {column}<?)",
                      (not route["light"], cutoff))
        return route["light"]
