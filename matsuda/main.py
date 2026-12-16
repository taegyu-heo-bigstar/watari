import os

from matsuda.service import create_app
from watari_common.common import Client, env_secret

viewer = "MATSUDA_VIEWER_TOKEN"
optional = {"viewer": env_secret(viewer)} if os.getenv(viewer) else {}
app = create_app(
    os.getenv("DB_PATH", "/data/matsuda.db"),
    Client("http://kira-task-force:8000", env_secret("RUNTIME_MATSUDA_TOKEN")),
    {**optional, "admin": env_secret("MATSUDA_ADMIN_TOKEN"), "runtime": env_secret("MATSUDA_ADMISSION_TOKEN"),
     "monitor": env_secret("MATSUDA_MONITOR_TOKEN"), "operator": env_secret("MATSUDA_OPERATOR_TOKEN")},
)
