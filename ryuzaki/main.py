import asyncio
import logging
import os
from contextlib import asynccontextmanager
from ryuzaki.service import Investigator,LocalModelPlanner,create_app
from ryuzaki.rules import RuleDetector
from watari_common.common import Client,env_secret

runtime=Client(os.getenv("RUNTIME_URL","http://kira-task-force:8000"),env_secret("RUNTIME_RYUZAKI_TOKEN"))
light_url=os.getenv("LIGHT_URL","http://light:8000")
rule_light=Client(light_url,env_secret("LIGHT_RYUZAKI_RULE_TOKEN"))
agent_light=Client(light_url,env_secret("LIGHT_RYUZAKI_TOKEN"))
url=os.getenv("RYUZAKI_LOCAL_LLM_URL")
planner=LocalModelPlanner(url,os.environ["RYUZAKI_LOCAL_LLM_MODEL"]) if url else None
agent=Investigator(runtime,agent_light,planner)
rules=RuleDetector(os.getenv("DB_PATH","/data/ryuzaki.db"),runtime,rule_light)
app=create_app(agent,env_secret("RYUZAKI_ADMIN_TOKEN"),rules)
log=logging.getLogger(__name__)

def poll_agent():
    for row in runtime.call("GET","/instances")[:20]:
        if not row["quarantined"]:
            try:
                agent.investigate(row["service_id"])
            except Exception as exc:
                log.warning("investigation failed (%s)",type(exc).__name__)

@asynccontextmanager
async def lifespan(app):
    async def monitor(fn,delay):
        while True:
            try:
                await asyncio.to_thread(fn)
            except Exception as exc:
                log.warning("%s failed (%s)",fn.__name__,type(exc).__name__)
            await asyncio.sleep(delay)
    tasks=[asyncio.create_task(monitor(rules.poll,30)),
           asyncio.create_task(monitor(poll_agent,60))]
    try:
        yield
    finally:
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks,return_exceptions=True)
app.router.lifespan_context=lifespan
