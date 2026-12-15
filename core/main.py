import os
from core.service import create_app
from watari_common.common import Client, env_secret

app=create_app(os.getenv("DB_PATH","/data/watari.db"),
    Client(os.getenv("RUNTIME_URL","http://kira-task-force:8000"),env_secret("RUNTIME_CORE_TOKEN")),
    {"admin":env_secret("CORE_ADMIN_TOKEN"),"misa":env_secret("MISA_INGEST_TOKEN")})
