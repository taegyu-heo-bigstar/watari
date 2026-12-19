"""Fixed role specifications. No caller-supplied Docker fields or host mounts."""
import io
import json
import os
import re
import secrets
import socket
import tarfile
import time
from pathlib import Path

import docker
import httpx

from watari_common.common import Client, canonical, digest

PORTS = {"ryuzaki": 8102, "light": 8101, "mikami": 8103, "matsuda": 8104}
LINKS = {
    "ryuzaki": ("LIGHT_RYUZAKI_TOKEN", "LIGHT_RYUZAKI_RULE_TOKEN"),
    "light": ("LIGHT_RYUZAKI_TOKEN", "LIGHT_RYUZAKI_RULE_TOKEN", "LIGHT_ASSIGNMENT_TOKEN", "MIKAMI_INTAKE_TOKEN"),
    "mikami": ("LIGHT_ASSIGNMENT_TOKEN", "MIKAMI_INTAKE_TOKEN", "MIKAMI_SIGNING_KEY"),
    "matsuda": ("MATSUDA_ADMISSION_TOKEN", "MATSUDA_MONITOR_TOKEN", "MATSUDA_OPERATOR_TOKEN"),
}
MODEL = {"LLM_PROVIDER", "LLM_MODEL", "LLM_API_KEY", "LLM_URL", "LLM_RESERVE_USD"}
BUDGET = {"LLM_DAILY_BUDGET_USD", "LLM_MAX_DAILY_CALLS", "LLM_TIMEOUT_SECONDS"}


def secret(key):
    # Internal credentials stay in the Runtime volume. No password in image or Docker Config.Env.
    folder = Path("/data/optional-keys")
    folder.mkdir(mode=0o700, exist_ok=True)
    path = folder / key
    if not path.exists():
        with open(path,"x", opener=lambda p, f: os.open(p, f, 0o600)) as stream:
            stream.write(secrets.token_hex(32))
    value = path.read_text().strip()
    if len(value) < 32:
        raise ValueError("invalid service credential")
    return value


def settings(role):
    path = Path("/settings") / (role + ".json")
    values = json.loads(path.read_text()) if path.exists() else {}
    prefix = role.upper() + "_"
    allowed = {"WATARI_" + prefix + "WEB_ADMINS"} if role != "ryuzaki" else {
        "RYUZAKI_MEMORY_LIMIT_BYTES", "RYUZAKI_CPU_LIMIT_PERCENT", "RYUZAKI_SCHEDULED_REVIEWS"}
    if role in ("ryuzaki", "light"):
        allowed |= BUDGET | {prefix + k for k in MODEL}
    if not isinstance(values, dict) or set(values) - allowed or any(
            not isinstance(v, str) or "\0" in v or len(v) > 16384 for v in values.values()):
        raise ValueError("invalid role settings")
    if role == "ryuzaki":
        values.setdefault("RYUZAKI_SCHEDULED_REVIEWS", os.getenv("RYUZAKI_SCHEDULED_REVIEWS", "1"))
    values["WATARI_UI_SECURE_COOKIE"] = os.getenv("WATARI_UI_SECURE_COOKIE", "false")
    return values


def archive(data):
    buf = io.BytesIO()
    encoded = canonical(data).encode()
    with tarfile.open(fileobj=buf, mode="w") as tar:
        item = tarfile.TarInfo("watari-role.json")
        item.mode = 0o600
        item.size = len(encoded)
        tar.addfile(item, io.BytesIO(encoded))
    return buf.getvalue()


class RoleDocker:
    def __init__(self, client):
        self.client = client
        owner = client.containers.get(socket.gethostname())
        labels = owner.labels
        self.project = labels["com.docker.compose.project"]
        if not re.fullmatch(r"[a-z0-9][a-z0-9_-]*", self.project) or labels.get(
                "com.docker.compose.service") != "kira-task-force":
            raise ValueError("unrecognized runtime")
        self.image = owner.attrs["Image"]
        self.network = self.project + "_management"
        self.network_id = owner.attrs["NetworkSettings"]["Networks"][self.network]["NetworkID"]
        self.owner = secret("INSTALLATION_ID")
        self.ids = Path("/data/optional-keys")
        for role in PORTS:
            if client.containers.list(filters={"label": [
                    "com.docker.compose.project=" + self.project,
                    "com.docker.compose.service=" + role]}):
                raise RuntimeError("stop legacy Compose services before transition")

    def name(self, role):
        if role not in PORTS:
            raise ValueError("unknown role")
        return self.project + "-optional-" + role

    def url(self, role):
        return "http://" + self.name(role) + ":8000"

    def config(self, role):
        p = role.upper()
        env = settings(role)
        required = [p + "_ADMIN_TOKEN", "RUNTIME_" + p + "_TOKEN", *LINKS[role]]
        env.update({key: secret(key) for key in required})
        if len({env[key] for key in required}) != len(required):
            raise ValueError("duplicate credential")
        env.update(WATARI_OPTIONAL_SERVICES="1", WATARI_GOVERNANCE="1",
                   LIGHT_URL=self.url("light"), MIKAMI_URL=self.url("mikami"))
        return env

    def lookup(self, role):
        try:
            obj = self.client.containers.get(self.name(role))
        except docker.errors.NotFound:
            return None
        if obj.labels.get("watari.installation") != self.owner or obj.labels.get("watari.optional") != role:
            raise ValueError("container ownership mismatch")
        if (self.ids / ("container-" + role)).read_text().strip() != obj.id:
            raise ValueError("container identity mismatch")
        return obj

    def status(self, role):
        obj = self.lookup(role)
        if obj is None:
            return "absent"
        if obj.status in ("created", "exited"):
            return "stopped"
        if obj.status != "running" or obj.attrs["Image"] != self.image:
            return "unavailable"
        networks = obj.attrs["NetworkSettings"]["Networks"]
        if set(networks) != {self.network} or networks[self.network]["NetworkID"] != self.network_id:
            return "unavailable"
        try:
            with httpx.Client(timeout=1, trust_env=False) as client:
                r = client.get(self.url(role) + "/health")
                if r.status_code == 200 and r.json().get("status") == "ok":
                    return "ready"
        except (httpx.HTTPError, ValueError):
            pass
        return "unavailable"

    def stop(self, role):
        obj = self.lookup(role)
        if obj and obj.status not in ("created", "exited"):
            obj.stop(timeout=5)
            obj.reload()
            if obj.status != "exited":
                raise RuntimeError("stop not confirmed")

    def start(self, role):
        env = self.config(role)
        spec = digest([self.image, self.network_id, role, PORTS[role], env])
        obj = self.lookup(role)
        if obj and obj.status not in ("created", "exited"):
            raise RuntimeError("stop role before repair")
        if obj and (obj.labels.get("watari.spec") != spec or obj.attrs["Image"] != self.image):
            obj.remove(v=False)
            obj = None
        if not obj:
            volume = self.project + "_" + role + "-db"
            obj = self.client.containers.create(
                self.image, ["python", "-m", "watari_common.launch", role],
                name=self.name(role), network=self.network,
                labels={"watari.optional": role, "watari.installation": self.owner, "watari.spec": spec},
                volumes={volume: {"bind": "/data", "mode": "rw"}},
                ports={"8000/tcp": ("127.0.0.1", PORTS[role])},
                cap_drop=["ALL"], security_opt=["no-new-privileges:true"],
                restart_policy={"Name": "no"})
            (self.ids / ("container-" + role)).write_text(obj.id)
        if not obj.put_archive("/run", archive(env)):
            raise RuntimeError("cannot provision role")
        obj.start()
        for _ in range(35):
            if self.status(role) == "ready":
                return
            time.sleep(.2)
        raise RuntimeError("role not ready")

    def runtime_token(self, role):
        return secret("RUNTIME_" + role.upper() + "_TOKEN")

    def signing_key(self):
        return secret("MIKAMI_SIGNING_KEY")

    def call(self, method, path, body):
        # The only allowed supervision target.
        return Client(self.url("matsuda"), secret("MATSUDA_ADMISSION_TOKEN")).call(method, path, body)

    def summary(self, role):
        with httpx.Client(timeout=2, trust_env=False) as client:
            r = client.get(self.url(role) + "/internal/summary",
                           headers={"Authorization": "Bearer " + self.runtime_token(role)})
            r.raise_for_status()
            return r.json()

    def scheduled(self):
        return settings("ryuzaki")["RYUZAKI_SCHEDULED_REVIEWS"] == "1"

    def external(self, roles):
        return [r for r in ("ryuzaki","light") if r in roles and
                settings(r).get(r.upper()+"_LLM_PROVIDER","").lower() in ("openai","gemini")]
