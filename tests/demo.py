"""Try the app on a laptop: no port 25, no DNS, no Docker. Every answer is made up (see fake_reacher.py).

  python -m tests.demo      then open http://127.0.0.1:8000, key: demo-key-demo-key-demo-key
"""
import asyncio
import json
import tempfile

import httpx
import uvicorn

from app import mx
from app.config import Settings
from app.main import create_app
from app.reacher import Reacher
from tests.fake_reacher import answer

KEY = "demo-key-demo-key-demo-key"


async def lookup(domain, resolver=None):
    provider = ("google", "microsoft", "other")[sum(map(ord, domain)) % 3]
    return mx.MX("ok", f"mx.{domain}", provider)


async def reply(request):
    await asyncio.sleep(0.3)
    return httpx.Response(200, json=answer(json.loads(request.content)["to_email"]))


if __name__ == "__main__":
    mx.lookup = lookup
    s = Settings(api_key=KEY, db_path=tempfile.mkdtemp() + "/demo.db", max_per_minute=1500, max_per_day=5000, concurrency=30)
    print(f"DEMO: answers are made up. http://127.0.0.1:8000  key: {KEY}")
    uvicorn.run(create_app(s, reacher=Reacher(s, httpx.MockTransport(reply))), port=8000, log_level="warning")
