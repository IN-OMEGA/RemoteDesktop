"""Real browser PNG downloads, cropped video recording and keyboard-controlled fullscreen dock."""
import asyncio
import json
import os
from pathlib import Path
from aiohttp import web
from playwright.async_api import async_playwright
from PIL import Image
import av
ROOT=Path(__file__).resolve().parent.parent

async def main():
    app=web.Application();app.router.add_get('/',lambda r:web.FileResponse(ROOT/'web/index.html'))
    app.router.add_static('/assets',ROOT/'assets');app.router.add_static('/',ROOT/'web')
    runner=web.AppRunner(app);await runner.setup();await web.TCPSite(runner,'127.0.0.1',8087).start()
    output=ROOT/'test-results';output.mkdir(exist_ok=True)
    result={}
    try:
        async with async_playwright() as p:
            browser=await p.chromium.launch(executable_path=os.environ.get('NEXUS_TEST_CHROMIUM'),args=['--autoplay-policy=no-user-gesture-required'])
            page=await browser.new_page(viewport={'width':1280,'height':900},accept_downloads=True)
            errors=[];page.on('pageerror',lambda e:errors.append(str(e)))
            actions=[]
            async def action(route):
                body=route.request.post_data_json
                actions.append(body['action'])
                await route.fulfill(json={'ok':True,'taskbar_locked':True,'scale':body.get('scale')})
            await page.route('**/api/action',action)
            await page.route('**/api/presence',lambda route: route.fulfill(json={'signed_in':True}))
            await page.route('**/api/status',lambda route: route.fulfill(status=503,body='Fixture'))
            await page.goto('http://127.0.0.1:8087')
            await page.wait_for_function("document.getElementById('message').textContent==='Fixture'",timeout=5000)
            await page.evaluate("""async()=>{
              connected=true;hostState={control:true,fps:30};sessionId='tools-test-session-12345';
              pc={connectionState:'connected'};channel={readyState:'open',bufferedAmount:0,send:()=>{}};
              window.source=document.createElement('canvas');source.width=640;source.height=360;
              let n=0;setInterval(()=>{const ctx=source.getContext('2d');ctx.fillStyle='#123456';ctx.fillRect(0,0,640,360);ctx.fillStyle=n++%2?'#dd3344':'#22cc55';ctx.fillRect(100,100,100,100)},33);
              video.srcObject=source.captureStream(30);video.style.display='block';$('empty').style.display='none';$('control').disabled=false;
              await video.play();setState('Connecté',true);
            }""")
            cdp=await page.context.new_cdp_session(page)
            await cdp.send('Browser.grantPermissions',{'origin':'http://127.0.0.1:8087','permissions':['keyboardLock']})
            await page.locator('#screen').click();await page.wait_for_function('keyboardLocked')
            assert await page.locator('.session-tools').is_hidden()
            assert await page.locator('.tools-reveal').count()==0
            await page.keyboard.press('Control+Period')
            await page.locator('.session-tools').wait_for(state='visible',timeout=1000)
            async with page.expect_download() as event:
                await page.locator('#toolCapture').click();await page.get_by_role('button',name='Entire screen',exact=True).click()
            shot=output/'tools-whole.png';await (await event.value).save_as(shot)
            assert Image.open(shot).size==(640,360);result['whole_screenshot_download']=True
            await page.locator('#toolCapture').click();await page.get_by_role('button',name='Select an area',exact=True).click()
            rect=await page.evaluate('imageRect()')
            async def drag():
                await page.mouse.move(rect['left']+rect['width']*.25,rect['top']+rect['height']*.25)
                await page.mouse.down();await page.mouse.move(rect['left']+rect['width']*.75,rect['top']+rect['height']*.75,steps=4);await page.mouse.up()
            async with page.expect_download() as event:await drag()
            shot=output/'tools-crop.png';await (await event.value).save_as(shot)
            assert Image.open(shot).size==(320,180);result['region_screenshot_download']=True
            for region in (False,True):
                await page.locator('#toolRecord').click()
                await page.get_by_role('button',name='Select an area' if region else 'Entire screen',exact=True).click()
                if region:await drag()
                await asyncio.sleep(1.6)
                async with page.expect_download() as event:await page.locator('#toolRecord').click()
                download=await event.value
                path=output/(('tools-region-record' if region else 'tools-whole-record')+Path(download.suggested_filename).suffix)
                await download.save_as(path)
                with av.open(str(path)) as container:
                    frames=list(container.decode(video=0));assert len(frames)>5
                    assert (frames[0].width,frames[0].height)==((320,180) if region else (640,360))
                result['region_recording_download' if region else 'whole_recording_download']=True
            await page.locator('#toolCmd').click();await page.locator('#toolClassroom').click();assert actions==['cmd','classroom']
            result['fixed_desktop_action_buttons']=True
            await page.locator('#toolTaskbar').click()
            await page.wait_for_function("document.querySelector('#toolTaskbar').getAttribute('aria-pressed')==='true'")
            assert actions[-1]=='taskbar-toggle'
            await page.locator('#toolHide').click()
            assert await page.locator('.session-tools').is_hidden()
            await page.mouse.move(1275,895)
            assert await page.locator('.session-tools').is_hidden()
            await page.evaluate("window.remoteKeys=[]; channel.send=data=>remoteKeys.push(JSON.parse(data))")
            await page.keyboard.press('Control+Period')
            await page.locator('.session-tools').wait_for(state='visible',timeout=1000)
            assert await page.evaluate("!remoteKeys.some(event=>event?.code==='Period')")
            result['fullscreen_control_period']=True

            await page.evaluate("""()=>{
              window.videoBeforeRefresh={stream:video.srcObject,url:location.href,
                message:$('message').textContent,session:sessionId,fullscreen:document.fullscreenElement};
              remoteKeys.length=0;
            }""")
            await page.locator('#toolVideoRefresh').click()
            assert await page.evaluate("""()=>{
              const before=videoBeforeRefresh;
              return remoteKeys.filter(event=>event?.type==='video-refresh').length===1
                &&video.srcObject===before.stream&&location.href===before.url
                &&$('message').textContent===before.message&&sessionId===before.session
                &&document.fullscreenElement===before.fullscreen&&document.activeElement===screen;
            }""")
            result['quiet_video_refresh_keeps_session_and_track']=True

            await page.locator('#toolRevert').click()
            assert await page.locator('.tool-menu button').all_text_contents()==['100%','125%','150%']
            await page.locator('.tool-menu').get_by_role('button',name='125%',exact=True).click()
            await page.locator('.tool-toast').get_by_text('Windows display scaling: 125%.').wait_for()
            assert actions[-1]=='set-scale'
            await page.keyboard.press('Control+Period')
            assert await page.locator('.session-tools').is_hidden()
            await page.evaluate('stopControls(false)')
            assert await page.locator('.session-tools').is_hidden()
            await page.keyboard.press('Control+Period')
            await page.locator('#toolRevert').wait_for(state='visible',timeout=1000)
            await page.locator('#toolHide').click()
            assert await page.locator('.session-tools').is_hidden()
            result['windowed_keyboard_open_and_close']=True
            await page.set_viewport_size({'width':390,'height':650})
            await page.evaluate("viewer.classList.add('expanded')")
            assert await page.locator('.session-tools').is_hidden()
            await page.keyboard.press('Control+Period')
            await page.locator('#toolRevert').wait_for(state='visible',timeout=1000)
            result['expanded_keyboard_open']=True
            # A second of stale video is discarded instead of delaying key/click feedback.
            lag=await page.evaluate("""()=>{
              const media={buffered:{length:1,start:()=>0,end:()=>10},currentTime:9,seeking:false,playbackRate:1};
              followLiveEdge(media);
              const first=media.currentTime;
              media.currentTime=9;followLiveEdge(media);
              const cooldown=media.currentTime,rate=media.playbackRate;
              followLiveEdge(media,true);
              return {first,cooldown,rate,refreshed:media.currentTime};
            }""")
            assert abs(lag['first']-9.92)<.001 and lag['cooldown']==9 and lag['rate']>1,lag
            assert abs(lag['refreshed']-9.92)<.001,lag
            result['desktop_live_edge_trim_and_seek_cooldown']=True
            adaptation_result=await page.evaluate('''() => {
              const originalRetry=retryStream, originalInterval=window.setInterval;
              const originalQuality=video.getVideoPlaybackQuality;
              let now=1000, frames=0, check, upgrade;
              retryStream=(_,promote=false)=>{upgrade=promote;};
              window.setInterval=callback=>{check=callback;return 0;};
              Object.defineProperty(performance,'now',{value:()=>now,configurable:true});
              video.getVideoPlaybackQuality=()=>({totalVideoFrames:frames});
              try {
                watchFlow();
                now+=7000;check();
                const survivedSuspension=upgrade===undefined;
                for(let i=0;i<7;i++){now+=1000;check();}
                const reduced=upgrade===false;
                adaptation=1;latency=30;watchFlow();
                for(let i=0;i<27;i++){now+=1000;lastPong=now;frames++;check();}
                const restored=upgrade===true;
                adaptation=3;setCadenceCeiling(60);
                return {survivedSuspension,reduced,restored,noUpgradeAt60:adaptation===0&&maxAdaptation===0};
              } finally {
                adaptation=0;setCadenceCeiling(120);retryStream=originalRetry;window.setInterval=originalInterval;
                delete performance.now;video.getVideoPlaybackQuality=originalQuality;
              }
            }''')
            assert adaptation_result=={'survivedSuspension':True,'reduced':True,'restored':True,'noUpgradeAt60':True},adaptation_result
            result['automatic_quality_reduction_and_recovery']=True
            assert not errors,errors
            await browser.close()
        print(json.dumps(result,indent=2));(output/'tools-probe.json').write_text(json.dumps(result,indent=2))
    finally:await runner.cleanup()

if __name__=='__main__':asyncio.run(main())
