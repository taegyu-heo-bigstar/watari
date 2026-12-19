import asyncio
import logging
import os
import time
from contextlib import asynccontextmanager
from ryuzaki.service import Investigator,create_app
from ryuzaki.reviews import SecurityReviews
from watari_common.llm import configured
from ryuzaki.rules import RuleDetector
from ryuzaki.outbox import ReportOutbox
from ryuzaki.rotation import Rotation
from watari_common.common import Client,env_secret

runtime=Client(os.getenv("RUNTIME_URL","http://kira-task-force:8000"),env_secret("RUNTIME_RYUZAKI_TOKEN"))
light_url=os.getenv("LIGHT_URL","http://light:8000")
rule_light=Client(light_url,env_secret("LIGHT_RYUZAKI_RULE_TOKEN"))
agent_light=Client(light_url,env_secret("LIGHT_RYUZAKI_TOKEN"))
optional = os.getenv("WATARI_OPTIONAL_SERVICES") == "1"
if optional:
    from .delivery import Routing
    rule_light.routing = agent_light.routing = Routing(runtime)
db_path=os.getenv("DB_PATH","/data/ryuzaki.db")
planner = configured("RYUZAKI", db_path)
reviews = SecurityReviews(db_path, runtime, agent_light, planner,
                          enabled=os.getenv("RYUZAKI_SCHEDULED_REVIEWS", "1") == "1")
outbox=ReportOutbox(db_path,agent_light,"agent_pending_reports")
agent=Investigator(runtime,agent_light,planner,outbox)
rules=RuleDetector(db_path,runtime,rule_light,
                   memory_limit=int(os.getenv("RYUZAKI_MEMORY_LIMIT_BYTES","0")) or None,
                   cpu_limit=float(os.getenv("RYUZAKI_CPU_LIMIT_PERCENT","0")) or None)
rotation=Rotation(20)
app=create_app(agent,env_secret("RYUZAKI_ADMIN_TOKEN"),rules,reviews)
log=logging.getLogger(__name__)

def poll_agent():
    outbox.flush()
    for row in rotation.select(runtime.call("GET","/instances")):
        if not row["quarantined"]:
            try:
                agent.investigate(row["service_id"], automatic=True)
            except Exception as exc:
                log.warning("investigation failed (%s)",type(exc).__name__)

@asynccontextmanager
async def lifespan(app):
    async def monitor(fn,delay):
        if optional:
            # Runtime authorizes workers only after the complete activation is verified.
            while True:
                try:
                    await asyncio.to_thread(agent_light.routing.destination)
                    break
                except Exception:
                    await asyncio.sleep(1)
        while True:
            try:
                await asyncio.to_thread(fn)
            except Exception as exc:
                log.warning("%s failed (%s)",fn.__name__,type(exc).__name__)
            # Anchor security checks to the wall clock, independent of API latency.
            await asyncio.sleep(300 - time.time() % 300 if delay is None else delay)
    tasks=[asyncio.create_task(monitor(rules.poll,30)),
           asyncio.create_task(monitor(poll_agent,60)),
           asyncio.create_task(monitor(reviews.tick,None))]
    try:
        yield
    finally:
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks,return_exceptions=True)
app.router.lifespan_context=lifespan
