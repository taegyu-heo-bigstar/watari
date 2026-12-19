"""Disposable Compose project only. No real video, accounts or external API calls."""
import os
import time
from uuid import uuid4

from compose_smoke import call, cli, ready

ROLES = ["ryuzaki", "light", "mikami", "matsuda"]
ADMIN = os.environ["CORE_ADMIN_TOKEN"]


def get():
    return call(8100, ADMIN, "GET", "/system/services")


def change(enabled, restore=False):
    data = get()
    body = {"enabled":enabled, "restore":restore, "revision":data["revision"]}
    plan = call(8100, ADMIN, "POST", "/system/services/plan", body)
    body.update(request_id=uuid4().hex,confirmation=plan["confirmation"])
    result = call(8100, ADMIN, "POST", "/system/services/apply", body)
    assert result["result"] == "APPLIED", result
    assert call(8100, ADMIN, "POST", "/system/services/apply", body) == result
    assert get()["authorized"] == enabled
    print("PASS", enabled, result["actual"], flush=True)


def key(name):
    return cli("docker","compose","exec","-T","kira-task-force","cat","/data/optional-keys/"+name)


def stats(ids):
    print(cli("docker", "stats", "--no-stream", "--format",
              "{{.Name}} {{.MemUsage}} {{.CPUPerc}}", *ids), flush=True)


def main():
    ready(8100)
    assert os.environ.get("RYUZAKI_SCHEDULED_REVIEWS") == "0"
    assert not get()["enabled"]
    assert len(cli("docker","compose","ps","-q").splitlines()) == 2
    assert all(v in ("absent","stopped") for v in get()["actual"].values())
    stats(cli("docker","compose","ps","-q").splitlines())
    change(ROLES[:1])
    # Exercise local-only reports, no Light container needed.
    ry = key("RYUZAKI_ADMIN_TOKEN")
    for _ in range(4):
        try:
            call(8102,ry,"POST","/monitor/poll")
            break
        except AssertionError:
            time.sleep(1)
    assert get()["summary"]["scheduled"] is False
    change(ROLES[:2])
    change(ROLES[:3])
    change(["ryuzaki","light","matsuda"])
    change(ROLES,True)
    project = os.environ.get("COMPOSE_PROJECT_NAME","watari")
    ids = [cli("docker","compose","ps","-q",r) for r in ("watari-core","kira-task-force")]
    ids += [project+"-optional-"+r for r in ROLES]
    assert len(set(cli("docker","inspect","-f","{{.Image}}",*ids).splitlines()))==1
    stats(ids)
    cli("docker","compose","restart","kira-task-force")
    for _ in range(50):
        try:
            if get()["authorized"] == ROLES:
                break
        except Exception:
            pass
        time.sleep(1)
    assert get()["authorized"] == ROLES
    assert get()["restore"]
    change([])
    assert all(v=="stopped" for v in get()["actual"].values())


if __name__=="__main__":
    main()
