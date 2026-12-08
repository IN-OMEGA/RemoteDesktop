"""Probe exam admission and independent administrator streams."""
import asyncio
from pathlib import Path
import sys
import tempfile
from types import SimpleNamespace
from unittest.mock import patch

from aiohttp import ClientSession, CookieJar
from aiohttp.test_utils import TestServer

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from host import server, web_auth
from host.configuration import adapt_profile, stream_profile


async def main(path):
    auth=web_auth.WebAuth(path)
    username,password=auth.credentials()
    administrator=password+'-admin'
    auth.set_admin_password(administrator)

    def host(label):
        state=SimpleNamespace(
            label=label, ws=None, web_session='', session_id='', nvenc={'available':False},
            snapshot=lambda:{'host':label}, reset_metrics=lambda:None, ice_servers=[],
            clipboard=SimpleNamespace(close=lambda:None),
            input=SimpleNamespace(last=1e30,release=lambda:None,event=lambda _:None),
        )
        async def disconnect():
            socket,state.ws=state.ws,None
            state.web_session='';state.session_id=''
            if socket and not socket.closed:await socket.close()
        state.disconnect=disconnect
        return state

    primary=host('primary')
    primary.web_auth=auth
    primary.admin_state=host('admin')
    original=stream_profile('premium')

    async def stream(state,socket,_audio):
        await socket.send_json({'host':state.label,'profile':state.profile})

    async def approve(*_args):return True

    app=server.create_app(primary,SimpleNamespace(approve=approve))
    async with TestServer(app) as endpoint:
        clients=[ClientSession(cookie_jar=CookieJar(unsafe=True)) for _ in range(3)]
        # Reuse the same listening server with distinct cookie jars.
        async def join(client,index,secret,mode):
            url=endpoint.make_url('/')
            response=await client.get(url)
            assert response.ok
            page=str(index)*32
            await client.post(endpoint.make_url('/api/presence'),json={'page':page})
            headers={'X-Nexus-Page':page}
            response=await client.post(endpoint.make_url('/api/login'),headers=headers,json={
                'username':username,'password':secret,'name':f'Person {index}','mode':mode,
            })
            return response, page, headers

        with patch.object(server,'run_stream',stream):
            owner,other,admin=clients
            try:
                response,owner_page,owner_headers=await join(owner,1,password,'exam')
                assert response.ok
                async with owner.ws_connect(endpoint.make_url('/api/stream').with_query(page=owner_page)) as first:
                    await first.send_json({'client_id':'x'*32,'profile':'premium','adaptation':2})
                    result=await first.receive_json(timeout=3)
                    assert result['host']=='primary'
                    assert (result['profile']['height'],result['profile']['fps'])==(1080,60)
                    response,_,_=await join(other,2,password,'nothing')
                    assert response.status==423
                    exam=await (await other.get(endpoint.make_url('/api/exam'))).json()
                    assert exam['blocked'] and 'Test' in exam['message']
                    response,admin_page,_=await join(admin,3,administrator,'nothing')
                    assert response.ok
                    async with admin.ws_connect(endpoint.make_url('/api/stream').with_query(page=admin_page)) as second:
                        await second.send_json({'client_id':'y'*32,'profile':'premium','compatibility':'safari'})
                        result=await second.receive_json(timeout=3)
                        assert result['host']=='admin'
                        assert (result['profile']['height'],result['profile']['fps'])==(720,60)
                        assert result['profile']['codec_profile']=='baseline'
                        assert primary.session_id=='x'*32 and primary.admin_state.session_id=='y'*32
                        response=await owner.post(endpoint.make_url('/api/disconnect'),headers={
                            **owner_headers,'X-Nexus-Session':'x'*32,
                        })
                        assert response.ok and primary.admin_state.session_id=='y'*32
                        exam=await (await other.get(endpoint.make_url('/api/exam'))).json()
                        assert not exam['blocked']
            finally:
                for client in clients:await client.close()

    assert adapt_profile(original.copy(),0)==original
    profiles=[adapt_profile(original.copy(),level) for level in range(4)]
    assert [profile['fps'] for profile in profiles]==[120,100,80,60]
    for profile in profiles:
        assert {key:value for key,value in profile.items() if key!='fps'}=={
            key:value for key,value in original.items() if key!='fps'
        }
    assert adapt_profile(stream_profile('1080p60'),3)['fps']==60
    print('PASS: exam lock, independent streams, 60 FPS floor and preserved image settings.')


if __name__=='__main__':
    # DPAPI storage is covered separately by web_auth_probe on a Windows desktop.
    with tempfile.TemporaryDirectory() as directory, patch.object(web_auth,'crypt',side_effect=lambda data,**_:data):
        asyncio.run(main(Path(directory)/'auth.bin'))
