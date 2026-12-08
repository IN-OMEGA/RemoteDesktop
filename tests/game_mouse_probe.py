"""Pointer Lock routing and relative SendInput construction without moving the real host cursor."""
import asyncio,json,sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent.parent))
from aiohttp import web
from playwright.async_api import async_playwright
from host.remote_input import RemoteInput
from browser_input_probe import SETUP
ROOT=Path(__file__).resolve().parent.parent

async def main():
    class State:
        control_allowed=True
        def error(self,message):raise AssertionError(message)
    remote=RemoteInput(State());events=[];remote.send=lambda event:events.append((event.mi.dx,event.mi.dy,event.mi.dwFlags))
    remote.event({'type':'relative-move','dx':15,'dy':-9})
    remote.event({'type':'relative-move','dx':99999,'dy':-99999})
    assert events==[(15,-9,0x2001),(2048,-2048,0x2001)],events
    app=web.Application();app.router.add_get('/',lambda r:web.FileResponse(ROOT/'web/index.html'));app.router.add_static('/',ROOT/'web')
    runner=web.AppRunner(app);await runner.setup();await web.TCPSite(runner,'127.0.0.1',8098).start()
    try:
        async with async_playwright() as p:
            browser=await p.chromium.launch();page=await browser.new_page(viewport={'width':1440,'height':1000})
            await page.goto('http://127.0.0.1:8098');await page.evaluate(SETUP)
            cdp=await page.context.new_cdp_session(page)
            await cdp.send('Browser.grantPermissions',{'origin':'http://127.0.0.1:8098','permissions':['keyboardLock']})
            await page.locator('#screen').click();await page.wait_for_function('keyboardLocked')
            await page.locator('#toolGameMouse').click();await page.wait_for_function('document.pointerLockElement===screen')
            await page.evaluate('commands=[]')
            await page.mouse.move(700,400);await page.wait_for_timeout(40)
            await page.mouse.move(730,420);await page.wait_for_timeout(40)
            values=await page.evaluate('commands')
            assert any(e['type']=='relative-move' and (e['dx'] or e['dy']) for e in values),values
            assert not any(e['type']=='move' for e in values),values
            await page.keyboard.down('Escape');await page.wait_for_function('document.pointerLockElement!==screen',timeout=4000);await page.keyboard.up('Escape')
            await page.evaluate('connected=false;busy=false')
            await browser.close()
        print('PASS: actual Pointer Lock, relative movement routing, bounded non-coalesced native events and Escape release; no host cursor injection.')
    finally:await runner.cleanup()

if __name__=='__main__':asyncio.run(main())
