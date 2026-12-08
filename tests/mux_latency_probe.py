"""Measure fragment delivery and verify decoded frames using synthetic input only."""
import io,json,sys,time
from pathlib import Path
from fractions import Fraction
from types import SimpleNamespace
import av
sys.path.insert(0,str(Path(__file__).resolve().parent.parent))
from host.tunnel_stream import TunnelMux

results=[]
for quality,profile,fps in [('performance','high',60),('premium','high',60),('performance','baseline',30),('balanced','baseline',60)]:
    state=SimpleNamespace(encoder='h264_nvenc',profile={'fps':fps,'bitrate':6000000,'quality':quality,'codec_profile':profile},
                          metrics={'encoded':0,'encoded_bytes':0})
    first=av.VideoFrame(1280,720,'nv12');first.pts=0;first.time_base=Fraction(1,90000)
    mux=TunnelMux(state,first,False);data=[mux.sink.drain()];first_chunk=None;elapsed=0;chunks=0
    for index in range(60):
        frame=av.VideoFrame(1280,720,'nv12');frame.pts=index*(90000//fps);frame.time_base=Fraction(1,90000)
        for plane in frame.planes:plane.update(bytes([40+index%160])*plane.buffer_size)
        start=time.perf_counter();chunk=mux.encode(frame,'video');elapsed+=time.perf_counter()-start
        if chunk:
            chunks+=1
            if first_chunk is None:first_chunk=round(index*1000/fps,1)
        data.append(chunk)
    mux.close();data.append(mux.sink.drain())
    count=sum(1 for _ in av.open(io.BytesIO(b''.join(data))).decode(video=0));assert count==60
    assert first_chunk==100,first_chunk  # Compatible player; gaming has no mux/fragment wait.
    results.append({'quality':quality,'profile':profile,'first_fragment_media_ms':first_chunk,
                    'encode_ms_per_frame':round(elapsed/60*1000,2),'fragments_before_close':chunks,'decoded':count})
destination=Path(sys.argv[1]) if len(sys.argv)>1 else Path('test-results/mux-after.json')
destination.write_text(json.dumps(results,indent=2),encoding='utf-8');print(json.dumps(results,indent=2))
