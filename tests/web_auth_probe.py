"""Check the login boundary and persistent, individually revocable browser sessions."""
import asyncio
from pathlib import Path
import sys
import tempfile
import time
from types import SimpleNamespace

from aiohttp import CookieJar
from aiohttp.test_utils import TestClient, TestServer

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from host.server import create_app
from host.web_auth import LIVE_SECONDS, SESSION_COOKIE, VISITOR_COOKIE, WebAuth


async def main():
    with tempfile.TemporaryDirectory() as directory:
        path = Path(directory) / 'web-auth.bin'
        auth = WebAuth(path)
        assert auth.visitor_limit() == 5
        auth.set_visitor_limit(2)
        username, password = auth.credentials()
        assert len(username) == len(password) == 16
        revoked = asyncio.Event()

        async def disconnect():
            state.web_session = ''
            revoked.set()

        state = SimpleNamespace(
            web_auth=auth, web_session='', ice_servers=[], snapshot=lambda: {},
            disconnect=disconnect, input=SimpleNamespace(last=1e30, release=lambda: None),
        )
        async with TestClient(TestServer(create_app(state, None)), cookie_jar=CookieJar(unsafe=True)) as client:
            login_page = await (await client.get('/')).text()
            assert all(value in login_page for value in ('lang="en"', 'id="login"', '>Sign in</h1>', '>Username</label>'))
            for private in ('/api/status', '/api/stream', '/api/control', '/app.js'):
                assert (await client.get(private)).status == 401
            page = 'a' * 32
            headers = {'X-Nexus-Page': page}
            assert (await client.post('/api/presence', json={'page': page, 'screen': '800 × 600'})).ok
            assert (await client.post('/api/presence', json={'page': 'b' * 32})).status == 409
            assert (await client.get('/')).status == 409
            assert auth.devices()[0]['online'] and not auth.devices()[0]['id']
            async with TestClient(TestServer(create_app(state, None)), cookie_jar=CookieJar(unsafe=True)) as other:
                assert (await other.get('/')).status == 200
                async with TestClient(TestServer(create_app(state, None))) as extra:
                    assert (await extra.get('/')).status == 503
                guest = next(row['visitor'] for row in auth.devices() if row['visitor'] != client.session.cookie_jar.filter_cookies(client.make_url('/'))[VISITOR_COOKIE].value)
                auth.kick(guest)
                assert (await other.get('/')).status == 403
                assert (await other.post('/api/presence', json={'page': 'c' * 32})).status == 403
            credentials = {'username': username, 'password': password}
            assert (await client.post('/api/login', json=credentials, headers={'Origin': 'https://example.org'})).status == 403
            wrong_password = await client.post('/api/login', json={**credentials, 'password': 'wrong'}, headers=headers)
            assert wrong_password.status == 401 and await wrong_password.text() == 'Incorrect username or password'
            response = await client.post('/api/login', json=credentials, headers=headers)
            assert response.status == 200
            cookie = response.cookies[SESSION_COOKIE]
            assert cookie['httponly'] and cookie['samesite'] == 'Strict' and int(cookie['max-age']) > 0
            token = cookie.value
            assert WebAuth(path).valid(token)
            assert WebAuth(path).visitor_limit() == 2
            assert (await client.post('/api/presence/release', data=page)).status == 204
            desktop_page = await (await client.get('/')).text()
            assert all(value in desktop_page for value in ('lang="en"', 'id="connectForm"', '>Remote desktop</strong>'))
            assert (await client.post('/api/presence', json={'page': page, 'screen': '1920 × 1080'})).ok
            assert (await client.get('/api/status', headers=headers)).status == 200
            assert (await client.get('/api/status')).status == 409
            revoked.clear()
            state.web_session = token
            assert auth.devices(token)[0]['desktop']
            visitor = auth.devices(token)[0]['visitor']
            state.web_page = (visitor, page)
            state.ws = SimpleNamespace(closed=False)
            last_heartbeat = time.monotonic() - LIVE_SECONDS + 2
            with auth.lock:
                auth.live[visitor]['seen'] = last_heartbeat
            await asyncio.sleep(1)
            with auth.lock:
                assert auth.live[visitor]['seen'] > last_heartbeat
            assert not revoked.is_set()
            await asyncio.to_thread(auth.kick,visitor)
            await asyncio.wait_for(revoked.wait(), 3)
            assert not WebAuth(path).valid(token)
            assert (await client.get('/api/status')).status == 401
            assert (await client.get('/')).status == 403
            for _ in range(20):
                response = await client.get('/')
                if response.status == 429:
                    break
            assert response.status == 429 and 1 <= int(response.headers['Retry-After']) <= 10
            assert (await client.head('/')).status == 200
            assert (await client.post('/api/presence', json={'page': page})).status == 403
            for _ in range(5):
                response = await client.post('/api/login', json=credentials, headers=headers)
                if response.status == 429:
                    break
            assert response.status == 429 and 1 <= int(response.headers['Retry-After']) <= 60
    print('PASS: login, visitor and request limits, duplicate tabs, exclusion, revocation and persistence.')


if __name__ == '__main__':
    asyncio.run(main())
