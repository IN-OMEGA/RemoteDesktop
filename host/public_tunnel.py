"""Application-owned Cloudflare Quick Tunnel. Each restart creates a fresh public URL."""
import asyncio
import os
from pathlib import Path
import re
import subprocess
import urllib.request


class QuickTunnel:
    def __init__(self,state,binary,port,data_dir,process_factory=None):
        self.state,self.binary,self.port=state,Path(binary),port
        self.data_dir=Path(data_dir)
        self.factory=process_factory or asyncio.create_subprocess_exec
        self.task=None;self.process=None;self.stopping=False
        self.last_error=''
        self.restart_event=asyncio.Event()

    def publish(self,url,status):
        changed=url!=self.state.public_url
        self.state.public_url=url;self.state.public_status=status
        path=self.data_dir/'public-url.txt'
        if url:path.write_text(url+'\n',encoding='utf-8')
        elif path.exists():path.unlink()
        if url and changed and getattr(self.state,'link_mailer',None):self.state.link_mailer.schedule(url)

    async def start(self):
        if self.task and not self.task.done():return
        self.stopping=False;self.data_dir.mkdir(parents=True,exist_ok=True)
        # Isolate Quick Tunnel from any unrelated named-tunnel credentials/configuration.
        (self.data_dir/'quick-tunnel.yml').write_text('{}\n',encoding='utf-8')
        self.task=asyncio.create_task(self.run())

    async def stop_process(self):
        process,self.process=self.process,None
        if process and process.returncode is None:
            try:process.terminate()
            except ProcessLookupError:return
            try:await asyncio.wait_for(process.wait(),5)
            except asyncio.TimeoutError:process.kill();await process.wait()

    async def read_output(self,process,address):
        while True:
            line=await process.stdout.readline()
            if not line:break
            text=line.decode('utf-8',errors='replace')
            if any(word in text.lower() for word in ('error','failed','incorrect usage')):self.last_error=text.strip()[:350]
            match=re.search(r'https://[a-z0-9-]+\.trycloudflare\.com',text)
            if match and not address.done():
                address.set_result(match.group(0))

    async def wait_until_ready(self,url):
        curl=Path(os.environ.get('SystemRoot',r'C:\Windows'))/'System32'/'curl.exe'
        while True:
            if curl.is_file():
                process=await asyncio.create_subprocess_exec(
                    str(curl),'-q','--head','--silent','--output',os.devnull,
                    '--write-out','%{http_code}','--max-time','5',url,
                    stdout=asyncio.subprocess.PIPE,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
                try:
                    output,_=await process.communicate()
                    if process.returncode==0 and output==b'200':return
                finally:
                    if process.returncode is None:
                        try:process.kill()
                        except ProcessLookupError:pass
                        await process.wait()
            elif await asyncio.to_thread(self.check_url,url):
                return
            await asyncio.sleep(1)

    @staticmethod
    def check_url(url):
        try:
            request=urllib.request.Request(url,method='HEAD')
            with urllib.request.urlopen(request,timeout=5) as response:
                return response.status==200 and response.url.rstrip('/')==url
        except OSError:
            return False

    async def activate(self,address):
        async with asyncio.timeout(90):
            url=await address
            self.state.public_status='Checking the Cloudflare link…'
            await self.wait_until_ready(url)
            if not self.restart_event.is_set():
                self.publish(url,'Public link active · Cloudflare Try')

    async def run(self):
        try:
            while not self.stopping:
                self.restart_event.clear();self.publish('','Creating the Cloudflare link…')
                self.last_error=''
                reader=exited=restarted=activation=None
                try:
                    if not self.binary.is_file():raise FileNotFoundError('cloudflared is missing from the Nexus View folder')
                    environment={k:v for k,v in os.environ.items() if not k.startswith('TUNNEL_')}
                    self.process=process=await self.factory(str(self.binary),'tunnel',
                        '--config',str(self.data_dir/'quick-tunnel.yml'),'--url',f'http://127.0.0.1:{self.port}',
                        '--protocol','auto','--no-autoupdate',stdout=asyncio.subprocess.PIPE,
                        stderr=asyncio.subprocess.STDOUT,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0),env=environment)
                    address=asyncio.get_running_loop().create_future()
                    reader=asyncio.create_task(self.read_output(process,address))
                    activation=asyncio.create_task(self.activate(address))
                    exited=asyncio.create_task(process.wait());restarted=asyncio.create_task(self.restart_event.wait())
                    done,_=await asyncio.wait((exited,restarted,activation),return_when=asyncio.FIRST_COMPLETED)
                    if activation in done and not exited.done() and not restarted.done():
                        await activation
                        await asyncio.wait((exited,restarted),return_when=asyncio.FIRST_COMPLETED)
                    if not self.restart_event.is_set():self.publish('','Tunnel interrupted · '+(self.last_error or 'retrying…'))
                except asyncio.TimeoutError:
                    self.publish('','The Cloudflare link is not responding. Retrying…')
                except (OSError,RuntimeError) as exc:self.publish('','Cloudflare unavailable: '+str(exc))
                finally:
                    await self.stop_process()
                    for task in (reader,exited,restarted,activation):
                        if task and not task.done():task.cancel()
                    await asyncio.gather(*(t for t in (reader,exited,restarted,activation) if t),return_exceptions=True)
                if not self.stopping and not self.restart_event.is_set():
                    try:await asyncio.wait_for(self.restart_event.wait(),10)
                    except asyncio.TimeoutError:pass
        finally:
            await self.stop_process();self.publish('','Tunnel stopped')

    async def restart(self):
        self.publish('','Refreshing the Cloudflare link…')
        self.restart_event.set()

    async def close(self):
        self.stopping=True
        if self.task:
            self.task.cancel();await asyncio.gather(self.task,return_exceptions=True);self.task=None
