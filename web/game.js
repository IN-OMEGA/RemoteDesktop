'use strict';
(()=>{
 let hardwarePreference='no-preference',codecProfile='high';
 async function supported(audio){
  if(!window.isSecureContext||!window.VideoDecoder||!window.MediaStreamTrackGenerator)return false;
  try{
   hardwarePreference='no-preference';codecProfile='high';
   for(const [codec,profile] of [['avc1.64002a','high'],['avc1.42e02a','baseline']]){
    const hardware=await VideoDecoder.isConfigSupported({codec,optimizeForLatency:true,hardwareAcceleration:'prefer-hardware'});
    if(hardware.supported){hardwarePreference='prefer-hardware';codecProfile=profile;break;}
   }
   const video=await VideoDecoder.isConfigSupported({codec:codecProfile==='high'?'avc1.64002a':'avc1.42e02a',optimizeForLatency:true,hardwareAcceleration:hardwarePreference});
   if(!video.supported)return false;
   return !audio||(window.AudioDecoder&&(await AudioDecoder.isConfigSupported({codec:'opus',sampleRate:48000,numberOfChannels:2})).supported);
  }catch{return false;}
 }
 function player(config,onFailure){
  let closed=false,waitingKey=true,pending=null,writing=false,audioAt=0;
  const counters={decoded:0,presented:0,dropped:0,decodeMs:0,queued:0,audioSeconds:0};
  const arrivals=new Map(),sources=new Set();
  const generator=new MediaStreamTrackGenerator({kind:'video'}),writer=generator.writable.getWriter();
  video.srcObject=new MediaStream([generator]);video.playbackRate=1;playVideo();
  const options={codec:config.video_codec,optimizeForLatency:true,hardwareAcceleration:hardwarePreference};
  function fail(error){if(!closed)onFailure(error);}
  async function present(){
   if(writing||closed)return;writing=true;
   try{
    while(pending&&!closed){
     const frame=pending;pending=null;
     try{await writer.write(frame);counters.presented++;}finally{frame.close();}
    }
   }catch(error){fail(error);}finally{writing=false;}
  }
  const decoder=new VideoDecoder({error:fail,output:frame=>{
   if(closed){frame.close();return;}
   counters.decoded++;
   const at=arrivals.get(frame.timestamp);arrivals.delete(frame.timestamp);
   if(at!==undefined)counters.decodeMs=performance.now()-at;
   if(pending){pending.close();counters.dropped++;}
   pending=frame;present();
  }});
  try{decoder.configure(options);}
  catch(error){decoder.close();writer.abort().catch(()=>{});generator.stop();throw error;}
  let sound=null,audioStream=null,audioDestination=null;
  if(config.audio){
   const Context=window.AudioContext||window.webkitAudioContext;
   if(!audioContext)audioContext=new Context({latencyHint:'interactive'});
   audioDestination=audioContext.createMediaStreamDestination();audioStream=audioDestination.stream;
   audioContext.resume().catch(()=>{});
   sound=new AudioDecoder({error:fail,output:data=>{
    try{
     if(closed||audioContext?.state!=='running')return;
     const now=audioContext.currentTime;
     if(audioAt>now+.15){counters.dropped++;return;}
     const buffer=audioContext.createBuffer(data.numberOfChannels,data.numberOfFrames,data.sampleRate);
     for(let channel=0;channel<data.numberOfChannels;channel++)
      data.copyTo(buffer.getChannelData(channel),{planeIndex:channel,format:'f32-planar'});
     const source=audioContext.createBufferSource();source.buffer=buffer;source.connect(audioContext.destination);source.connect(audioDestination);
     sources.add(source);source.onended=()=>{sources.delete(source);source.disconnect();};
     audioAt=Math.max(now+.015,audioAt);source.start(audioAt);audioAt+=buffer.duration;
     counters.audioSeconds+=buffer.duration;
    }finally{data.close();}
   }});
   const description=Uint8Array.from(atob(config.audio_description),character=>character.charCodeAt(0));
   sound.configure({codec:'opus',sampleRate:48000,numberOfChannels:2,description});
  }
  function recover(){
   if(closed)return;
   waitingKey=true;decoder.reset();decoder.configure(options);arrivals.clear();
   if(pending){pending.close();pending=null;}
   send({type:'video-refresh'});
  }
  return {stats:counters,audioStream,recover,append(payload){
   if(closed||payload.byteLength<11)return;
   const header=new DataView(payload),kind=header.getUint8(0),key=header.getUint8(1)===1;
   const timestamp=Number(header.getBigUint64(2)),data=new Uint8Array(payload,10);
   try{
    if(kind===1){
     if(decoder.decodeQueueSize>3){counters.dropped++;recover();}
     if(waitingKey&&!key){counters.dropped++;return;}
     if(key)waitingKey=false;
     arrivals.set(timestamp,performance.now());
     while(arrivals.size>8)arrivals.delete(arrivals.keys().next().value);
     decoder.decode(new EncodedVideoChunk({type:key?'key':'delta',timestamp,data}));
     counters.queued=decoder.decodeQueueSize;
    }else if(kind===2&&sound&&sound.decodeQueueSize<8)
     sound.decode(new EncodedAudioChunk({type:'key',timestamp,data}));
   }catch(error){fail(error);}
  },close(){
   if(closed)return;closed=true;
   if(pending){pending.close();pending=null;}
   decoder.close();sound?.close();arrivals.clear();
   for(const source of sources){try{source.stop();source.disconnect();}catch{}}sources.clear();
   audioStream?.getTracks().forEach(track=>track.stop());audioDestination?.disconnect();
   writer.abort().catch(()=>{});generator.stop();
  }};
 }
 window.gameMedia={supported,player,get codecProfile(){return codecProfile;}};
 const mouseButton=document.createElement('button');mouseButton.type='button';mouseButton.id='toolGameMouse';
  mouseButton.title='Gaming mouse: capture movement (hold Esc for 2 seconds to release)';mouseButton.setAttribute('aria-label','Gaming mouse');
 mouseButton.innerHTML='<svg viewBox="0 0 24 24" aria-hidden="true" fill="none" stroke="currentColor" stroke-width="1.8"><circle cx="12" cy="12" r="7"/><path d="M12 1v6m0 10v6M1 12h6m10 0h6"/><circle cx="12" cy="12" r="1"/></svg>';
 document.querySelector('.session-tools').insertBefore(mouseButton,$('toolHide'));
 function updateMouseButton(){mouseButton.hidden=appleMobile||$('profile').value!=='gaming'||!screen.requestPointerLock;}
 updateMouseButton();$('profile').addEventListener('change',updateMouseButton);
 mouseButton.onclick=async()=>{
  if(document.pointerLockElement===screen){document.exitPointerLock();return;}
  if(!activateControls({keyboard:true}))return;
  try{await screen.requestPointerLock({unadjustedMovement:true});}
  catch{try{await screen.requestPointerLock();}catch{message('The browser denied mouse capture.');}}
 };
 document.addEventListener('pointerlockchange',()=>{
  mouseButton.setAttribute('aria-pressed',String(document.pointerLockElement===screen));
  if(document.pointerLockElement===screen)screen.focus({preventScroll:true});else releaseLocalInput();
 });
})();
