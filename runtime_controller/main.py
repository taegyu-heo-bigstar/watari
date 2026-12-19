import os
from runtime_controller.docker_adapter import DockerRuntime
from runtime_controller.service import Runtime, create_app
from watari_common.common import Client, env_secret

if os.getenv("WATARI_OPTIONAL_SERVICES") == "1":
    from .optional_docker import RoleDocker
    from .services import Services

    tokens = {"core": env_secret("RUNTIME_CORE_TOKEN")}
    docker = DockerRuntime()
    runtime = Runtime(os.getenv("DB_PATH","/data/runtime.db"), docker, None,
                      os.getenv("CONFIG_ROOT","/managed-configs"))
    driver = RoleDocker(docker.client)
    runtime.services = Services(runtime, driver, tokens)
    app = create_app(runtime, tokens, driver)
    runtime.services.install(app)
else:
    tokens={role:env_secret("RUNTIME_"+role.upper()+"_TOKEN") for role in ("core","light","ryuzaki")}
    supervisor = None
    if os.getenv("WATARI_GOVERNANCE") == "1":
        tokens.update(mikami=env_secret("RUNTIME_MIKAMI_TOKEN"), matsuda=env_secret("RUNTIME_MATSUDA_TOKEN"))
        supervisor = Client("http://matsuda:8000", env_secret("MATSUDA_ADMISSION_TOKEN"))
    if len(set(tokens.values())) != len(tokens):
        raise RuntimeError("Runtime role tokens must be distinct")
    app=create_app(Runtime(os.getenv("DB_PATH","/data/runtime.db"),DockerRuntime(),
                           env_secret("MIKAMI_SIGNING_KEY" if supervisor else "LIGHT_SIGNING_KEY"),os.getenv("CONFIG_ROOT","/managed-configs")),tokens,supervisor)
