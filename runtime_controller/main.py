import os
from runtime_controller.docker_adapter import DockerRuntime
from runtime_controller.service import Runtime, create_app
from watari_common.common import env_secret

tokens={role:env_secret("RUNTIME_"+role.upper()+"_TOKEN") for role in ("core","light","ryuzaki")}
if len(set(tokens.values())) != len(tokens):
    raise RuntimeError("Runtime role tokens must be distinct")
app=create_app(Runtime(os.getenv("DB_PATH","/data/runtime.db"),DockerRuntime(),
                       env_secret("LIGHT_SIGNING_KEY"),os.getenv("CONFIG_ROOT","/managed-configs")),tokens)
