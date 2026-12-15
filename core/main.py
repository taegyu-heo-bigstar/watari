import os
import asyncio
from contextlib import asynccontextmanager
from core.service import create_app
from watari_common.common import Client, env_secret

app=create_app(os.getenv("DB_PATH","/data/watari.db"),
    Client(os.getenv("RUNTIME_URL","http://runtime:8000"),env_secret("RUNTIME_CORE_TOKEN")),
    Client(os.getenv("LIGHT_URL","http://light:8000"),env_secret("LIGHT_CORE_TOKEN")),
    {"admin":env_secret("CORE_ADMIN_TOKEN"),"misa":env_secret("MISA_INGEST_TOKEN")})

@asynccontextmanager
async def lifespan(app):
    async def monitor():
        while True:
            try:
                await asyncio.to_thread(app.state.poll)
            except Exception:
                pass
            await asyncio.sleep(30)
    task=asyncio.create_task(monitor())
    try:
        yield
    finally:
        task.cancel()
app.router.lifespan_context=lifespan
