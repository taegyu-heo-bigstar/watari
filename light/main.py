import os
from light.service import create_app
from watari_common.common import Client, env_secret

app=create_app(os.getenv("DB_PATH","/data/light.db"),
    Client(os.getenv("RUNTIME_URL","http://runtime:8000"),env_secret("RUNTIME_LIGHT_TOKEN")),
    {"admin":env_secret("LIGHT_ADMIN_TOKEN"),"core":env_secret("LIGHT_CORE_TOKEN"),
     "ryuzaki":env_secret("LIGHT_RYUZAKI_TOKEN")},env_secret("LIGHT_SIGNING_KEY"))
