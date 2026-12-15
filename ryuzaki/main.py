import asyncio
import logging
import os
from contextlib import asynccontextmanager
from ryuzaki.service import Investigator,LocalModelPlanner,create_app
from watari_common.common import Client,env_secret

runtime=Client(os.getenv("RUNTIME_URL","http://runtime:8000"),env_secret("RUNTIME_RYUZAKI_TOKEN"))
light=Client(os.getenv("LIGHT_URL","http://light:8000"),env_secret("LIGHT_RYUZAKI_TOKEN"))
url=os.getenv("RYUZAKI_LOCAL_LLM_URL")
planner=LocalModelPlanner(url,os.environ["RYUZAKI_LOCAL_LLM_MODEL"]) if url else None
agent=Investigator(runtime,light,planner)
app=create_app(agent,env_secret("RYUZAKI_ADMIN_TOKEN"))
log=logging.getLogger(__name__)

def poll():
    for row in runtime.call("GET","/instances")[:20]:
        if not row["quarantined"]:
            try:
                agent.investigate(row["service_id"])
            except Exception as exc:
                log.warning("investigation failed (%s)",type(exc).__name__)

@asynccontextmanager
async def lifespan(app):
    async def monitor():
        while True:
            try:
                await asyncio.to_thread(poll)
            except Exception as exc:
                log.warning("poll failed (%s)",type(exc).__name__)
            await asyncio.sleep(60)
    task=asyncio.create_task(monitor())
    try:
        yield
    finally:
        task.cancel()
app.router.lifespan_context=lifespan
