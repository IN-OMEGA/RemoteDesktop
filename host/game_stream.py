"""Frame-at-a-time H.264/Opus fallback: no MP4 mux or segment accumulation."""
import asyncio
import base64
from concurrent.futures import ThreadPoolExecutor
from fractions import Fraction
import re
import struct
import time
import av
from aiortc.mediastreams import MediaStreamError
from host.capture import DesktopTrack
from host.audio import LoopbackTrack
from host.encoder import context


class GameEncoder:
    def __init__(self,state,frame,audio):
        self.state=state
        self.video=context(state.encoder,frame.width,frame.height,state.profile['fps'],state.profile['bitrate'],
                           state.profile.get('quality','performance'),state.profile.get('codec_profile','high'))
        self.audio=None
        if audio:
            self.audio=av.CodecContext.create('libopus','w')
            self.audio.sample_rate=48000;self.audio.layout='stereo';self.audio.format='s16'
            self.audio.time_base=Fraction(1,48000);self.audio.bit_rate=128000
            self.audio.options={'application':'lowdelay','frame_duration':'20'};self.audio.open()
        self.origin=frame.pts*frame.time_base

    def encode(self,frame,kind):
        start=time.perf_counter()
        if kind=='video':
            frame.pict_type=av.video.frame.PictureType.I if getattr(self.state,'force_keyframe',False) else av.video.frame.PictureType.NONE
            self.state.force_keyframe=False
            packets=self.video.encode(frame)
            self.state.metrics['encoded']+=1
            self.state.metrics['encode_ms']=round((time.perf_counter()-start)*1000,2)
        else:packets=self.audio.encode(frame)
        output=[]
        for packet in packets:
            stamp=max(0,int((packet.pts*packet.time_base-self.origin)*1_000_000))
            payload=struct.pack('>BBQ',1 if kind=='video' else 2,1 if packet.is_keyframe else 0,stamp)+bytes(packet)
            self.state.metrics['encoded_bytes']+=len(payload);output.append(payload)
        return output

    def close(self):self.video=None;self.audio=None


async def run_game_stream(state,ws,wants_audio):
    state.video=video=DesktopTrack(state)
    state.audio=audio=LoopbackTrack(state) if wants_audio else None
    worker=ThreadPoolExecutor(max_workers=1,thread_name_prefix='GameEncoder')
    encoder=None;pending={}
    async def work(callback,*args):
        future=asyncio.get_running_loop().run_in_executor(worker,callback,*args)
        try:return await asyncio.shield(future)
        except asyncio.CancelledError:await future;raise
    try:
        first=await asyncio.wait_for(video.recv(),12)
        def initialize():
            nonlocal encoder
            try:encoder=GameEncoder(state,first,audio is not None)
            except Exception:
                if state.encoder!='h264_nvenc':raise
                state.error('Jeu : NVENC indisponible, repli logiciel.');state.encoder='libx264'
                encoder=GameEncoder(state,first,audio is not None)
        await work(initialize)
        first_packets=await work(encoder.encode,first,'video')
        if not first_packets:raise RuntimeError('No initial H.264 frame')
        sps=re.search(b'\x00\x00(?:\x00)?\x01\x67(.{3})',first_packets[0][10:],re.DOTALL)
        if not sps:raise RuntimeError('Missing H.264 parameters')
        state.codec_profile=state.profile.get('codec_profile','high');state.active=True
        await state.session_connected()
        await ws.send_json({'type':'ready','mode':'webcodecs','session_id':state.session_id,
                           'video_codec':'avc1.'+sps.group(1).hex(),'width':first.width,'height':first.height,
                           'fps':state.profile['fps'],'fps_ceiling':state.profile.get('fps_ceiling',state.profile['fps']),
                           'audio':audio is not None,
                           'audio_description':base64.b64encode(encoder.audio.extradata).decode() if encoder.audio else None})
        for packet in first_packets:await ws.send_bytes(packet)
        pending[asyncio.create_task(video.recv())]='video'
        if audio:pending[asyncio.create_task(audio.recv())]='audio'
        while state.ws is ws and not ws.closed:
            done,_=await asyncio.wait(pending,return_when=asyncio.FIRST_COMPLETED)
            for task in done:
                kind=pending.pop(task)
                try:frame=task.result()
                except MediaStreamError:
                    if kind=='audio':
                        audio.stop()
                        state.audio=None
                        audio=None
                        continue
                    raise
                for packet in await work(encoder.encode,frame,kind):await asyncio.wait_for(ws.send_bytes(packet),3)
                pending[asyncio.create_task((video if kind=='video' else audio).recv())]=kind
    except asyncio.CancelledError:raise
    except Exception as exc:
        state.error('Jeu : '+str(exc))
        if not ws.closed:
            await ws.send_json({'type':'error','retryable':True,'message':'Gaming stream interrupted: '+str(exc)})
            await ws.close(code=1011)
    finally:
        for task in pending:task.cancel()
        await asyncio.gather(*pending,return_exceptions=True)
        try:
            if encoder:await work(encoder.close)
        finally:worker.shutdown(wait=True,cancel_futures=True)
