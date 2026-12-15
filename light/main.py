import os
from light.service import create_app
from watari_common.common import Client, env_secret

app=create_app(os.getenv("DB_PATH","/data/light.db"),
    Client(os.getenv("RUNTIME_URL","http://kira-task-force:8000"),env_secret("RUNTIME_LIGHT_TOKEN")),
    {"admin":env_secret("LIGHT_ADMIN_TOKEN"),"ryuzaki_rule":env_secret("LIGHT_RYUZAKI_RULE_TOKEN"),
     "ryuzaki_agent":env_secret("LIGHT_RYUZAKI_TOKEN")},env_secret("LIGHT_SIGNING_KEY"))
