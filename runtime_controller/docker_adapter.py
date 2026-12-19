import hashlib
import json
import time

class DockerRuntime:
    """No generic Docker proxy. All operations target exact managed container IDs."""
    def __init__(self, client=None):
        if client is None:
            import docker
            client = docker.from_env(timeout=8)
        self.client = client

    def inspect(self, docker_id):
        obj = self.client.containers.get(docker_id)
        obj.reload()
        a = obj.attrs
        labels = a.get("Config", {}).get("Labels") or {}
        state = a.get("State", {})
        return {"id": obj.id, "managed": labels.get("watari.managed") == "true",
                "service_id": labels.get("watari.service_id"),
                "service_type": labels.get("watari.service_type"),
                "status": state.get("Status", "unknown"),
                "health": state.get("Health", {}).get("Status", "unknown"),
                "restart_policy": a.get("HostConfig", {}).get("RestartPolicy", {}).get("Name") or "no",
                "started_at": state.get("StartedAt"),
                "networks": sorted(x.get("NetworkID") for x in
                    (a.get("NetworkSettings", {}).get("Networks") or {}).values() if x.get("NetworkID"))}

    def discovery_inventory(self):
        network = self.client.networks.get("watari-media")
        attrs = network.attrs
        if (attrs.get("Name") != "watari-media" or attrs.get("Driver") != "bridge"
                or attrs.get("Internal") is not True):
            raise ValueError("private media network required")
        entries = []
        for did, endpoint in (attrs.get("Containers") or {}).items():
            address = endpoint.get("IPv4Address", "").split("/")[0]
            if not address or len(did) != 64:
                continue
            row = self.inspect(did)
            if (row["id"] == did and row["managed"] and network.id in row["networks"]
                    and row["status"] == "running" and row["restart_policy"] == "no"
                    and row["service_id"] and row["service_type"] in ("ringo", "misa", "eyes")):
                entries.append({"docker_id": did, "address": address,
                                "service_id": row["service_id"], "service_type": row["service_type"]})
        # A newly provisioned managed Misa cannot start until its first
        # connection is configured. It has no IP and cannot answer UDP yet.
        created = self.client.containers.list(all=True, filters={
            "status": "created", "label": ["watari.managed=true", "watari.service_type=misa",
                                           "watari.discovery=1"]})
        for obj in created:
            if "watari-media" not in obj.attrs["NetworkSettings"]["Networks"]:
                continue
            row = self.inspect(obj.id)
            if (row["status"] == "created" and row["restart_policy"] == "no"
                    and row["managed"] and row["service_type"] == "misa" and row["service_id"]):
                entries.append({"docker_id": obj.id, "address": None,
                                "service_id": row["service_id"], "service_type": "misa"})
        return entries

    def image_metadata(self, docker_id):
        from .versions import LABEL_KEYS
        obj = self.client.containers.get(docker_id)
        obj.reload()
        if obj.id != docker_id:
            raise ValueError("full container ID mismatch")
        image_id = obj.attrs.get("Image")
        image = self.client.images.get(image_id)
        if image.id != image_id:
            raise ValueError("image identity mismatch")
        labels = image.attrs.get("Config", {}).get("Labels") or {}
        return {"image_id": image_id, "repo_digests": image.attrs.get("RepoDigests") or [],
                "labels": {k: labels[k] for k in LABEL_KEYS if k in labels}}

    def ringo_backend_image(self, gateway_id, backend_id):
        gateway = self.client.containers.get(gateway_id)
        backend = self.client.containers.get(backend_id)
        gateway.reload()
        backend.reload()
        if gateway.id != gateway_id or backend.id != backend_id:
            raise ValueError("identity mismatch")
        g = gateway.attrs.get("Config",{}).get("Labels") or {}
        b = backend.attrs.get("Config",{}).get("Labels") or {}
        mode = backend.attrs.get("HostConfig",{}).get("NetworkMode","")
        project = g.get("com.docker.compose.project")
        if not project or b.get("com.docker.compose.project") != project or g.get("com.docker.compose.service") != "gateway" or b.get("com.docker.compose.service") != "backend":
            raise ValueError("not the same Ringo Compose project")
        if not mode.startswith("container:") or self.client.containers.get(mode.split(":",1)[1]).id != gateway_id:
            raise ValueError("not sharing the registered gateway namespace")
        return self.image_metadata(backend_id)

    def operate(self, docker_id, operation):
        obj = self.client.containers.get(docker_id)
        if operation == "start":
            obj.start()
        elif operation == "stop":
            obj.stop(timeout=5)
        elif operation == "restart":
            obj.restart(timeout=5)
        else:
            raise ValueError("unsupported operation")

    def ping(self):
        return bool(self.client.ping())

    def eyes_metrics(self,docker_id):
        from datetime import datetime,timezone
        import re
        obj=self.client.containers.get(docker_id)
        obj.reload()
        if obj.id!=docker_id:
            raise ValueError("identity mismatch")
        health=obj.attrs.get("State",{}).get("Health",{})
        entries=health.get("Log") or []
        if health.get("Status")!="healthy" or not entries:
            raise ValueError("health unavailable")
        last=entries[-1]
        raw=last.get("Output","")
        if last.get("ExitCode")!=0 or len(raw)>2048:
            raise ValueError("telemetry unavailable")
        stamp=datetime.fromisoformat(last["End"].replace("Z","+00:00"))
        age=(datetime.now(timezone.utc)-stamp).total_seconds()
        if not -5<=age<=20:
            raise ValueError("stale observation")
        data=json.loads(raw)
        model=data.get("model")
        depth,capacity=data.get("queue_depth"),data.get("queue_capacity")
        if data.get("kind")!="misa-eyes-health-v1" or not isinstance(model,str) or not re.fullmatch(r"[A-Za-z0-9_.-]{1,128}",model) or type(depth) is not int or type(capacity) is not int or not 0<=depth<=capacity<=65536:
            raise ValueError("invalid observation")
        return {"status":"OBSERVED","model":model,"model_version":None,"queue_depth":depth,
                "queue_capacity":capacity,"observed_at":int(stamp.timestamp())}

    def observe(self, docker_id):
        obj = self.client.containers.get(docker_id)
        state = self.inspect(docker_id)
        result = {"status": state["status"], "health": state["health"], "networks": state["networks"]}
        if state["status"] == "running":
            stats = obj.stats(stream=False)
            result["memory_bytes"] = stats.get("memory_stats", {}).get("usage")
            cpu,previous=stats.get("cpu_stats") or {},stats.get("precpu_stats") or {}
            try:
                work=cpu["cpu_usage"]["total_usage"]-previous["cpu_usage"]["total_usage"]
                total=cpu["system_cpu_usage"]-previous["system_cpu_usage"]
                cores=cpu.get("online_cpus") or len(cpu["cpu_usage"].get("percpu_usage",[]))
                result["cpu_percent"]=round(work/total*cores*100,2) if total>0 and work>=0 and cores>0 else None
            except (KeyError,TypeError,ZeroDivisionError):
                result["cpu_percent"]=None
            # Process count only: command lines may contain credentials.
            result["process_count"] = len(obj.top().get("Processes", []))
        return result

    def network(self, network_id):
        net = self.client.networks.get(network_id)
        net.reload()
        return {"id": net.id, "dedicated": (net.attrs.get("Labels") or {}).get("watari.security_isolatable") == "true"}

    def disconnect(self, docker_id, network_id):
        self.client.networks.get(network_id).disconnect(docker_id, force=False)

    def reconnect(self, docker_id, network_id):
        self.client.networks.get(network_id).connect(docker_id)

    def verify_connection(self,docker_id,cfg):
        fingerprint=hashlib.sha256(json.dumps(cfg,sort_keys=True,separators=(",",":"),ensure_ascii=False).encode()).hexdigest()
        deadline=time.monotonic()+25
        while time.monotonic()<deadline:
            obj=self.client.containers.get(docker_id)
            obj.reload()
            health=obj.attrs.get("State",{}).get("Health",{})
            logs=health.get("Log",[])
            if health.get("Status")=="healthy" and logs and logs[-1].get("Output","").strip()==fingerprint:
                return True
            if obj.attrs.get("State",{}).get("Status") in ("exited","dead"):
                return False
            time.sleep(1)
        return False
