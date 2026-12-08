"""Real NVENC -> frame WebSocket -> WebCodecs -> video, without host automations."""
import asyncio,json,sys
import av
from PIL import Image
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent.parent))
from aiohttp import web
from playwright.async_api import async_playwright
from host.server import State,create_app
from auth_fixture import protect_test_host,TEST_PASSWORD

async def main():
    state=State();protect_test_host(state)
    class UI:
        async def approve(self,*args):return True
    runner=web.AppRunner(create_app(state,UI()),access_log=None);await runner.setup()
    await web.TCPSite(runner,'127.0.0.1',8096).start()
    try:
        async with async_playwright() as p:
            browser=await p.chromium.launch(args=['--autoplay-policy=no-user-gesture-required'])
            page=await browser.new_page(bypass_csp=True,extra_http_headers={'X-Forwarded-For':'203.0.113.8'})
            errors=[];page.on('pageerror',lambda error:errors.append(str(error)))
            await page.goto('http://127.0.0.1:8096')
            print('Capabilities',await page.evaluate('gameMedia.supported(true)'),flush=True)
            await page.locator('#token').fill(state.token);await page.locator('#remotePassword').fill(TEST_PASSWORD)
            await page.locator('#audio').check();await page.locator('#connect').click()
            try:await page.wait_for_function('gameTunnel&&video.videoWidth>0&&video.currentTime>.5',timeout=25000)
            except Exception:
                print('Failure',await page.locator('#message').text_content(),list(state.errors),errors);raise
            await page.wait_for_timeout(2500)
            result=await page.evaluate('({width:video.videoWidth,height:video.videoHeight,time:video.currentTime,stats:tunnelPlayers[0].stats,controls:commandSocket?.readyState===WebSocket.OPEN})')
            assert result['stats']['presented']>30 and result['stats']['audioSeconds']>0,result
            assert result['controls'] and state.desktop_actions is None
            async with page.expect_download() as event:
                await page.evaluate('sessionTools.capture({x:0,y:0,w:1,h:1})')
            await (await event.value).save_as('test-results/game-capture.png')
            assert Image.open('test-results/game-capture.png').size==(result['width'],result['height'])
            await page.evaluate('sessionTools.startRecording({x:0,y:0,w:1,h:1})')
            await page.wait_for_timeout(1200)
            async with page.expect_download() as event:await page.evaluate('sessionTools.stopRecording()')
            download=await event.value
            recording=Path('test-results/game-record'+Path(download.suggested_filename).suffix)
            await download.save_as(recording)
            with av.open(str(recording)) as recorded:
                assert recorded.streams.audio and sum(1 for _ in recorded.decode(video=0))>5
            result['capture_and_recording_with_audio']=True
            identity=state.session_id
            await page.evaluate('tunnelPlayers[0].recover()');await page.wait_for_timeout(1500)
            assert await page.evaluate('video.currentTime')>result['time']+.5
            assert state.session_id==identity and not errors,errors
            await page.locator('#disconnect').click()
            # Unsupported/broken decoder must fall back without removing either credential.
            await page.goto('http://127.0.0.1:8096')
            await page.evaluate("()=>{gameMedia.player=()=>{throw new Error('simulated decoder failure')}}")
            await page.locator('#token').fill(state.token);await page.locator('#remotePassword').fill(TEST_PASSWORD)
            await page.locator('#connect').click()
            await page.wait_for_function('connected&&!gameTunnel&&video.currentTime>.5',timeout=25000)
            result['decoder_failure_compatible_fallback']=True
            await page.locator('#disconnect').click();await browser.close()
            print(json.dumps(result,indent=2));Path('test-results/game-stream.json').write_text(json.dumps(result,indent=2))
    finally:await runner.cleanup()

if __name__=='__main__':
    import multiprocessing
    multiprocessing.freeze_support()
    asyncio.run(main())
