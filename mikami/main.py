import os

from mikami.service import create_app
from watari_common.common import Client, env_secret

viewer = "MIKAMI_VIEWER_TOKEN"
optional = {"viewer": env_secret(viewer)} if os.getenv(viewer) else {}
app = create_app(
    os.getenv("DB_PATH", "/data/mikami.db"),
    Client(os.getenv("LIGHT_URL","http://light:8000"), env_secret("LIGHT_ASSIGNMENT_TOKEN")),
    Client("http://kira-task-force:8000", env_secret("RUNTIME_MIKAMI_TOKEN")),
    {**optional, "admin": env_secret("MIKAMI_ADMIN_TOKEN"), "light": env_secret("MIKAMI_INTAKE_TOKEN")},
    env_secret("MIKAMI_SIGNING_KEY"),
)
