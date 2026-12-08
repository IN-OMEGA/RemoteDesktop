"""Measure command-to-visible-pixel delay on an owned animated window, never GTA/user input."""
import asyncio,ctypes,json,statistics,sys,time,tkinter as tk
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent.parent))
from aiohttp import web
from playwright.async_api import async_playwright
from host.server import State,create_app
from host.display import display_info
from auth_fixture import protect_test_host,TEST_PASSWORD

async def main():
    ctypes.windll.user32.SetProcessDPIAware()
    root=tk.Tk();root.title('Nexus - isolated latency probe');root.geometry('240x180+100+100');root.attributes('-topmost',True)
    canvas=tk.Canvas(root,background='#20ff20',highlightthickness=0);canvas.pack(fill='both',expand=True);root.update()
    state=State();protect_test_host(state)
    def event(data):
        state.input.last=time.monotonic()
        if data.get('type')=='key' and data.get('down'):
            canvas.configure(background='#ff2020' if data.get('code')=='KeyA' else '#20ff20');root.update()
    state.input.event=event  # Only the owned canvas changes; no SendInput, Chrome launch or DPI change.
    class UI:
        async def approve(self,*args):return True
    runner=web.AppRunner(create_app(state,UI()),access_log=None);await runner.setup();await web.TCPSite(runner,'127.0.0.1',8097).start()
    running=True
    async def pump():
        while running:root.update();await asyncio.sleep(.005)
    task=asyncio.create_task(pump());results={}
    try:
        screen=display_info();point=[(canvas.winfo_rootx()+canvas.winfo_width()/2)/screen['width'],(canvas.winfo_rooty()+canvas.winfo_height()/2)/screen['height']]
        async with async_playwright() as p:
            browser=await p.chromium.launch(args=['--autoplay-policy=no-user-gesture-required'])
            for mode in ('compatible_mp4','game_frames'):
                page=await browser.new_page(bypass_csp=True,extra_http_headers={'X-Forwarded-For':'203.0.113.8'})
                await page.goto('http://127.0.0.1:8097')
                if mode=='compatible_mp4':await page.evaluate('gameMedia.supported=async()=>false')
                await page.locator('#token').fill(state.token);await page.locator('#remotePassword').fill(TEST_PASSWORD)
                await page.locator('#connect').click();await page.wait_for_function('video.videoWidth>0&&video.currentTime>.5',timeout=25000)
                samples=[]
                for index in range(8):
                    milliseconds=await page.evaluate("""([x,y,red])=>new Promise((resolve,reject)=>{
                      const c=document.createElement('canvas');c.width=c.height=1;const g=c.getContext('2d');
                      const begin=performance.now(),timeout=setTimeout(()=>reject(new Error('Pixel update timed out')),4000);
                      send({type:'key',code:red?'KeyA':'KeyB',down:true});
                      function sample(){
                        g.drawImage(video,x*video.videoWidth,y*video.videoHeight,1,1,0,0,1,1);
                        const pixel=g.getImageData(0,0,1,1).data;
                        if(red?pixel[0]>150&&pixel[1]<120:pixel[1]>150&&pixel[0]<120){clearTimeout(timeout);resolve(performance.now()-begin);}
                        else video.requestVideoFrameCallback(sample);
                      }
                      video.requestVideoFrameCallback(sample);
                    })""",[*point,index%2==0])
                    samples.append(round(milliseconds,1));await asyncio.sleep(.08)
                results[mode]={'samples_ms':samples,'median_ms':round(statistics.median(samples),1),'raw_decoder':await page.evaluate('gameTunnel')}
                await page.locator('#disconnect').click();await page.close()
            await browser.close()
        assert results['game_frames']['raw_decoder'] and not results['compatible_mp4']['raw_decoder']
        assert results['game_frames']['median_ms']<results['compatible_mp4']['median_ms'],results
        print(json.dumps(results,indent=2));Path('test-results/game-latency.json').write_text(json.dumps(results,indent=2))
    finally:
        running=False;task.cancel();await asyncio.gather(task,return_exceptions=True);root.destroy();await runner.cleanup()

if __name__=='__main__':
    import multiprocessing
    multiprocessing.freeze_support()
    asyncio.run(main())
