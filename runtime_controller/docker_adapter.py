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

    def observe(self, docker_id):
        obj = self.client.containers.get(docker_id)
        state = self.inspect(docker_id)
        result = {"status": state["status"], "health": state["health"], "networks": state["networks"]}
        if state["status"] == "running":
            stats = obj.stats(stream=False)
            result["memory_bytes"] = stats.get("memory_stats", {}).get("usage")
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
