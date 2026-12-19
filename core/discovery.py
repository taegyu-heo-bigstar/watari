"""Core only suggests a registration when Docker independently identifies the sender."""
from collections import Counter

from fastapi import Request

from watari_common.discovery import SERVICE_ID, discover


def install(app, admin, runtime):
    @app.post("/system/discovery")
    def scan(request: Request):
        admin(request)
        result = discover("all")
        if result["state"] != "ok":
            return result
        inventory = runtime.call("GET", "/system/discovery")
        for record in inventory:
            if (record["address"] is None and not record["known"]
                    and SERVICE_ID.fullmatch(record["service_id"])):
                result["items"].append(dict(role="misa", id=record["service_id"],
                    name=record["service_id"], address=None, status="created", conflict=False))
        occurrences = Counter(item["id"].lower() for item in result["items"])
        for item in result["items"]:
            candidates = [c for c in inventory if c["service_id"].lower() == item["id"].lower()]
            item["registration"] = None
            if item["conflict"] or occurrences[item["id"].lower()] > 1 or len(candidates) > 1:
                item["reason"] = "duplicate"
            elif item["status"] != "created" and not item["compatible"]:
                item["reason"] = "incompatible"
            elif not candidates:
                item["reason"] = "unmanaged"
            else:
                match = candidates[0]
                if (match["address"], match["service_type"], match["service_id"]) != (
                        item["address"], item["role"], item["id"]):
                    item["reason"] = "mismatch"
                elif match["known"]:
                    item["reason"] = "known"
                else:
                    item["reason"] = "candidate"
                    item["registration"] = {k: match[k] for k in ("docker_id", "service_type", "service_id")}
        return result


if __name__ == "__main__":
    # Keep management HTTP off the untrusted media interface.
    import uvicorn
    from watari_common.discovery import local_network

    uvicorn.run("core.main:app", host=str(local_network("wtadmin0").ip),
                port=8000, proxy_headers=False, workers=1)
