import os
from light.service import create_app
from watari_common.llm import configured
from watari_common.common import Client, env_secret

governed = os.getenv("WATARI_GOVERNANCE") == "1"
mikami = Client(os.getenv("MIKAMI_URL","http://mikami:8000"), env_secret("MIKAMI_INTAKE_TOKEN")) if governed else None
extra = {"mikami": env_secret("LIGHT_ASSIGNMENT_TOKEN")} if governed else {}
db_path = os.getenv("DB_PATH","/data/light.db")
app=create_app(db_path,
    Client(os.getenv("RUNTIME_URL","http://kira-task-force:8000"),env_secret("RUNTIME_LIGHT_TOKEN")),
    {**extra, "admin":env_secret("LIGHT_ADMIN_TOKEN"),"ryuzaki_rule":env_secret("LIGHT_RYUZAKI_RULE_TOKEN"),
     "ryuzaki_agent":env_secret("LIGHT_RYUZAKI_TOKEN")}, None if governed else env_secret("LIGHT_SIGNING_KEY"), mikami, configured("LIGHT", db_path))
