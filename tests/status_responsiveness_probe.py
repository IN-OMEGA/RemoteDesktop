"""Slow Windows telemetry must not block signaling/commands on the asyncio thread."""
import asyncio,time,sys,threading
from pathlib import Path
from types import SimpleNamespace
sys.path.insert(0,str(Path(__file__).resolve().parent.parent))
from aiohttp.test_utils import TestClient,TestServer
from host.server import create_app
from auth_fixture import protect_test_host

async def main():
    entered=threading.Event()
    def snapshot():entered.set();time.sleep(.4);return {}
    async def disconnect():pass
    state=SimpleNamespace(token='test-code',ice_servers=[],snapshot=snapshot,disconnect=disconnect,
                          input=SimpleNamespace(last=1e30,release=lambda:None))
    access=protect_test_host(state)
    async with TestClient(TestServer(create_app(state,None))) as client:
        headers={'Authorization':'Bearer test-code','X-Nexus-Access':access}
        slow=asyncio.create_task(client.get('/api/status',headers=headers))
        assert await asyncio.to_thread(entered.wait,2)
        assert not slow.done(),'Telemetry blocked the event loop'
        start=time.perf_counter()
        assert (await client.get('/api/profiles',headers=headers)).status==200
        assert time.perf_counter()-start<.2,'Other requests waited for telemetry'
        assert (await slow).status==200
    print('PASS: 400 ms telemetry collection leaves the event loop responsive.')

if __name__=='__main__':asyncio.run(main())
