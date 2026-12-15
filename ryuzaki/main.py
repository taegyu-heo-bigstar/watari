import os
from ryuzaki.service import Investigator,create_app
from watari_common.common import Client,env_secret
app=create_app(Investigator(Client(os.getenv("RUNTIME_URL","http://runtime:8000"),env_secret("RUNTIME_RYUZAKI_TOKEN")),
    Client(os.getenv("LIGHT_URL","http://light:8000"),env_secret("LIGHT_RYUZAKI_TOKEN"))),
    env_secret("RYUZAKI_ADMIN_TOKEN"))
