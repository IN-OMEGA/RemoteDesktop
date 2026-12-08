"""DPI snapshot/restore and delayed preparation cancellation; no real DPI/app changes."""
import asyncio
import ctypes
from pathlib import Path
import sys
import threading
import time
from aiohttp.test_utils import TestClient, TestServer
sys.path.insert(0,str(Path(__file__).resolve().parent.parent))
from host.desktop_actions import DesktopActions,DisplayScaleRange,ScaleSnapshot
from host.server import State, create_app

class Api:
    relative=1
    fail_restore=False
    def rc_save_scale(self,p):ctypes.cast(p,ctypes.POINTER(ScaleSnapshot)).contents.relative=self.relative;return 0
    def scale_range(self,_):return DisplayScaleRange(minimum=-2,current=self.relative,maximum=3)
    def rc_restore_scale(self,p):
        if self.fail_restore:return 5
        self.relative=ctypes.cast(p,ctypes.POINTER(ScaleSnapshot)).contents.relative;return 0

async def main():
    api=Api();actions=DesktopActions('unused');actions.scale_api=lambda:api;actions.scale_range=api.scale_range
    launches=[];actions.launch=launches.append
    assert actions.restore()==[] and api.relative==1
    assert actions.prepare()==[] and api.relative==-1
    api.fail_restore=True;assert actions.restore() and actions.original_scale is not None
    api.fail_restore=False;assert actions.restore()==[] and api.relative==1
    assert actions.restore()==[] and launches==['chrome']
    # Disconnect waits for an already-running preparation before restoring its snapshot.
    entered=threading.Event()
    original=actions.prepare
    def slow_prepare():entered.set();time.sleep(.12);return original()
    actions.prepare=slow_prepare
    state=State();state.desktop_actions=actions;state.setup_desktop=True;state.session_id='real-person-test'
    task=asyncio.create_task(state.session_connected())
    await asyncio.to_thread(entered.wait)
    task.cancel();await state.disconnect()
    await asyncio.gather(task,return_exceptions=True)
    assert api.relative==1 and actions.original_scale is None

    actions.prepare=original
    state.password_auth.valid=lambda _:True
    async with TestClient(TestServer(create_app(state,None))) as client:
        state.session_id='restore-action-test'
        state.active=True
        assert actions.prepare()==[] and api.relative==-1
        headers={'Authorization':f'Bearer {state.token}','X-Nexus-Session':state.session_id}
        body={'action':'set-scale','scale':100}
        unauthorized=await client.post('/api/action',headers={**headers,'X-Nexus-Session':'old'},json=body)
        assert unauthorized.status==403 and api.relative==-1
        api.fail_restore=True
        failed=await client.post('/api/action',headers=headers,json=body)
        assert failed.status==400 and api.relative==-1
        api.fail_restore=False
        invalid=await client.post('/api/action',headers=headers,json={**body,'scale':175})
        assert invalid.status==400 and api.relative==-1
        for percent,relative in ((150,0),(100,-2),(125,-1),(125,-1)):
            response=await client.post('/api/action',headers=headers,json={**body,'scale':percent})
            assert await response.json()=={'scale':percent} and api.relative==relative and state.active
        await state.disconnect()
        assert api.relative==1 and actions.original_scale is None
    print('PASS: original DPI restored, canceled setup is safe, authorized remote action selects 100%, 125%, or 150%.')

if __name__=='__main__':asyncio.run(main())
