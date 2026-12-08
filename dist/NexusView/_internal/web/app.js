'use strict';
const $ = id => document.getElementById(id);
let pc, channel, poll, statsTimer, lastStats, latency=0, hostState={}, samples=[], connected=false, busy=false;
let pingTimer, gamepadTimer;
let playbackTimer,audioContext;
let disconnectTimer;
let adaptation=0,retryTimer,retries=0,recovering=false,restoreControl=false,attempt=0;
let lastTransport='';
let maxAdaptation=3;
let flowTimer,lastPong=0;
let hostStatsRequest;
let sessionId='',tunnelSocket=null,tunnelPlayers=[];
let commandSocket=null;
let rtcFallbackTimer;
let gameCapable=false,gameTunnel=false;
let requestedDesktopSetup=false;
let lastReport='',lastReportAt=0;
const video=$('video'), screen=$('screen');
const remoteAudio=$('remoteAudio');
const appleMobile=/iPhone|iPad|iPod/.test(navigator.userAgent)||(navigator.platform==='MacIntel'&&navigator.maxTouchPoints>1);
$('compatibility').checked=appleMobile;
$('compatibility').onchange=()=>{if(appleMobile)$('compatibility').checked=true;};
video.muted=true;video.defaultMuted=true;video.playsInline=true;
async function playVideo(){
 if((!video.srcObject&&!video.getAttribute('src'))||!video.paused)return;
 try{await video.play();}
 catch(error){if(video.srcObject&&video.paused){message('Safari delayed autoplay. Retrying…');reportClient('playback',error.name);}}
}
video.addEventListener('loadedmetadata',playVideo);
video.addEventListener('canplay',playVideo);
video.addEventListener('playing',()=>reportClient('video-playing'));
video.addEventListener('error',()=>reportClient('video-error',String(video.error?.code||'')));
function unlockAudio(){
 if(!$('audio').checked)return;
 try{
  const Context=window.AudioContext||window.webkitAudioContext;
  if(Context&&!audioContext)audioContext=new Context();
  if(audioContext&&audioContext.state!=='running')audioContext.resume().catch(()=>{});
  if((remoteAudio.srcObject||remoteAudio.getAttribute('src'))&&remoteAudio.paused)remoteAudio.play().catch(()=>{});
 }catch{}
}
// Reuse normal page gestures if iOS temporarily suspends media, without an extra play button.
document.addEventListener('pointerdown',()=>{if(connected){playVideo();unlockAudio();}},{passive:true});
window.addEventListener('pageshow',()=>{if(connected)playVideo();});
document.addEventListener('visibilitychange',()=>{
 if(document.hidden||!connected)return;
 lastPong=performance.now();
 window.playbackGuard?.reset();
 if(tunnelSocket&&!gameTunnel)followLiveEdge(video);
 playVideo();unlockAudio();
});
if(window.IntersectionObserver)new IntersectionObserver(entries=>{if(connected&&entries.some(e=>e.isIntersecting))playVideo();}).observe(video);
function message(text){$('message').textContent=text;}
async function api(path,body){
 const controller=new AbortController(),deadline=setTimeout(()=>controller.abort(),20000);
 let r;
 try{r=await fetch('/api/'+path,{signal:controller.signal,method:body?'POST':'GET',headers:{...nexusPageHeaders,'X-Nexus-Session':sessionId,...(body?{'Content-Type':'application/json'}:{})},body:body?JSON.stringify(body):undefined});}
 catch(error){if(error.name==='AbortError')throw new Error('The host PC is not responding. Check the link and try again.');throw error;}
 finally{clearTimeout(deadline);}
 if(!r.ok){const err=new Error(await r.text());err.status=r.status;throw err;}return r.json();
}
function reportClient(event,error=''){

 const decoder=gameTunnel?tunnelPlayers[0]?.stats:null;
 const data={event,error,connection:pc?.connectionState,ice:pc?.iceConnectionState,signaling:pc?.signalingState,width:video.videoWidth,height:video.videoHeight,paused:video.paused,ready:video.readyState,frames:video.getVideoPlaybackQuality?.().totalVideoFrames,time:Math.round(video.currentTime*100)/100,transport:tunnelSocket?'https':'webrtc',renderer:gameTunnel?'webcodecs':tunnelSocket?'mse':'webrtc',decode_ms:decoder?.decodeMs,decode_queue:decoder?.queued,decoder_dropped:decoder?.dropped};
 const key=JSON.stringify(data),now=performance.now();if(key===lastReport&&now-lastReportAt<10000)return;
 lastReport=key;lastReportAt=now;api('client-state',data).catch(()=>{});
}
function send(event){
 if(channel?.readyState!=='open')return;
 if(['move','relative-move'].includes(event.type)&&channel.bufferedAmount>=2048)return;
 try{channel.send(JSON.stringify(event));}catch{}
}
function release(){send({type:'release'});}
function transportConnected(){return pc?.connectionState==='connected'||tunnelSocket?.readyState===WebSocket.OPEN;}
function controls(){return connected&&transportConnected()&&hostState.control&&$('control').checked&&inputFocused();}
function setState(text,on=false){$('connectionState').textContent=text;$('stateDot').classList.toggle('active',on);$('liveDot').classList.toggle('active',on);$('streamTag').textContent=on?'LIVE':'STANDBY';$('inputToolbar').hidden=!on;window.sessionTools?.setAvailable(on);}
function reset(keepView=false){
 attempt++;
 clearTimeout(retryTimer);clearInterval(flowTimer);
 gameTunnel=false;
 window.remoteClipboard?.reset();
 if(!keepView)window.sessionTools?.endSession();
 window.neonKeyboard?.close();
 window.playbackGuard?.reset();
 if(keepView)releaseLocalInput();else stopControls(false);
 clearTimeout(rtcFallbackTimer);
 release();connected=false;busy=false;clearInterval(poll);clearInterval(statsTimer);clearInterval(pingTimer);clearInterval(gamepadTimer);clearInterval(playbackTimer);clearTimeout(disconnectTimer);
 if(pc){pc.onconnectionstatechange=null;pc.close();pc=null;}channel=null;
 if(tunnelSocket){tunnelSocket.onclose=null;tunnelSocket.close();tunnelSocket=null;}
 if(commandSocket){commandSocket.onclose=null;commandSocket.close();commandSocket=null;}
 for(const player of tunnelPlayers)player.close();tunnelPlayers=[];sessionId='';
 video.srcObject=null;video.style.display='none';$('empty').style.display='flex';lastStats=null;
 remoteAudio.pause();remoteAudio.srcObject=null;
 video.playbackRate=1;remoteAudio.playbackRate=1;
 if(audioContext){audioContext.close().catch(()=>{});audioContext=null;}
 $('connect').disabled=false;$('disconnect').disabled=true;$('profile').disabled=false;$('audio').disabled=false;
 $('quality').disabled=false;$('bandwidth').disabled=false;$('inspect').disabled=false;
 $('compatibility').disabled=appleMobile;
 $('control').checked=false;$('control').disabled=true;$('gamepad').checked=false;$('gamepad').disabled=true;
 setState('Offline');
}
async function disconnect(){
 const closing=api('disconnect',{}).catch(()=>{});
 reset();recovering=false;adaptation=0;
 await closing;message('Session ended.');
}
$('disconnect').onclick=disconnect;
$('connectForm').onsubmit=async e=>{
 e.preventDefault();if(busy||connected)return;busy=true;
 const current=++attempt;
 if(!recovering){
  adaptation=0;retries=0;restoreControl=false;
  lastTransport='';maxAdaptation=3;
  requestedDesktopSetup=e.isTrusted&&!navigator.webdriver;
 }else requestedDesktopSetup=false;

 unlockAudio();
 $('connect').disabled=true;$('disconnect').disabled=false;$('profile').disabled=true;$('audio').disabled=true;
 $('quality').disabled=true;$('bandwidth').disabled=true;$('inspect').disabled=true;
 $('compatibility').disabled=true;
 setState('Connecting');message('Finding the fastest connection…');
 try{
  const initial=await api('status');if(current!==attempt)return;showDisplay(initial);
  gameCapable=!appleMobile&&!$('compatibility').checked&&$('profile').value==='gaming'&&!!(await window.gameMedia?.supported($('audio').checked));
  if(current!==attempt)return;
  sessionId=Array.from(crypto.getRandomValues(new Uint8Array(16)),b=>b.toString(16).padStart(2,'0')).join('');
  const internet=initial.tunnel_required||!isLocalAddress(location.hostname);
  if((recovering&&lastTransport==='tunnel')||(internet&&!initial.ice_servers?.length)){connectTunnel();return;}
  pc=new RTCPeerConnection({iceServers:internet?(initial.ice_servers||[]):[]});const session=pc;
  session.canFallback=internet&&(!recovering||lastTransport!=='webrtc');
  const videoTransceiver=pc.addTransceiver('video',{direction:'recvonly'});
  if('jitterBufferTarget' in videoTransceiver.receiver){try{videoTransceiver.receiver.jitterBufferTarget=0;}catch{}}
  const capabilities=RTCRtpReceiver.getCapabilities?.('video');
  let h264=capabilities?.codecs.filter(c=>c.mimeType.toLowerCase()==='video/h264')||[];
  if($('compatibility').checked)h264=h264.filter(c=>c.sdpFmtpLine?.includes('profile-level-id=42e0')&&c.sdpFmtpLine?.includes('packetization-mode=1'));
  const rank=c=>c.sdpFmtpLine?.includes('profile-level-id=64')?0:c.sdpFmtpLine?.includes('profile-level-id=4d')?1:2;
  h264.sort((a,b)=>rank(a)-rank(b));
  if(capabilities&&!h264.length)throw new Error('This browser does not report a compatible H.264 profile.');
  if(h264.length&&videoTransceiver.setCodecPreferences)videoTransceiver.setCodecPreferences(h264);
  if($('audio').checked)pc.addTransceiver('audio',{direction:'recvonly'});
  channel=pc.createDataChannel('commands',{ordered:true});
  channel.onmessage=e=>{const data=JSON.parse(e.data);if(data.type==='pong'){lastPong=performance.now();latency=performance.now()-data.at;$('latency').innerHTML=Math.round(latency)+' <small>ms</small>';}};
  const stream=new MediaStream(),sound=new MediaStream();
  pc.ontrack=e=>{
   if(pc!==session)return;
   if(e.track.kind==='video'){
    stream.addTrack(e.track);video.srcObject=stream;video.style.display='block';$('empty').style.display='none';
    e.track.onunmute=playVideo;playVideo();
   }else{
    sound.addTrack(e.track);
    remoteAudio.srcObject=sound;remoteAudio.muted=false;
    remoteAudio.play().catch(()=>{});
   }
  };
  pc.onconnectionstatechange=()=>{
   if(pc!==session)return;
   reportClient('connection');
   if(pc.connectionState==='connected'){
    clearTimeout(rtcFallbackTimer);
    clearTimeout(disconnectTimer);
    if(connected){setState('Connected · WebRTC',true);message('Connection restored.');return;}
    lastTransport='webrtc';connected=true;busy=false;setState('Connected · WebRTC',true);message('Connected. Tap or click the desktop to control it.');
    if(appleMobile)requestAnimationFrame(()=>screen.scrollIntoView({behavior:'smooth',block:'center'}));
    $('control').disabled=false;$('gamepad').disabled=!window.isSecureContext;
    watchFlow();
    statsTimer=setInterval(receiverStats,1000);poll=setInterval(hostStats,1000);hostStats();
    pingTimer=setInterval(()=>send({type:'ping',at:performance.now()}),500);
    gamepadTimer=setInterval(gamepad,50);
    playVideo();playbackTimer=setInterval(()=>{playVideo();unlockAudio();},1000);
   }else if(pc.connectionState==='disconnected'){
    release();setState('Reconnecting…');message('Network connection interrupted. Reconnecting automatically…');
    clearTimeout(disconnectTimer);disconnectTimer=setTimeout(()=>{
     if(pc===session&&session.connectionState!=='connected'){
      retryStream('The stream stopped responding.');
     }
    },12000);
   }else if(['failed','closed'].includes(pc.connectionState)){
    if(session.canFallback&&pc.connectionState==='failed'&&!connected){fallbackToTunnel(session);return;}
    const failed=pc.connectionState==='failed';
    if(failed&&(connected||recovering)){retryStream('The WebRTC connection was interrupted.');return;}
    reset();
    message(failed?'Could not establish the video connection (ICE). Check Wi-Fi and the host PC firewall.':'The host PC closed the session.');
   }
  };
  pc.oniceconnectionstatechange=()=>{if(pc===session)reportClient('ice');};
  await pc.setLocalDescription(await pc.createOffer());
  const gathered=await waitForIce(session,2000);
  if(pc!==session)return;
  const internetCandidate=/a=candidate:[^\r\n]* typ (?:srflx|relay)(?: |\r|\n|$)/.test(session.localDescription.sdp);
  if(session.canFallback&&!gathered&&!internetCandidate){fallbackToTunnel(session);return;}
  message('Code accepted. Opening the remote desktop…');
  const answer=await api('offer',{sdp:pc.localDescription.sdp,type:'offer',internet,prepare_desktop:requestedDesktopSetup,client_id:sessionId,adaptation,profile:$('profile').value,audio:$('audio').checked,bitrate_mbps:$('bandwidth').value||null,quality:$('quality').value||null,compatibility:$('compatibility').checked?'safari':null});
  if(pc!==session)return;
  setCadenceCeiling(answer.fps_ceiling);
  await pc.setRemoteDescription(answer);
  if(session.canFallback&&session.connectionState!=='connected')rtcFallbackTimer=setTimeout(()=>fallbackToTunnel(session),3500);
 }catch(err){
  if(current!==attempt)return;
  if(recovering&&!err.status)retryStream(err.message);
  else{reset();recovering=false;message(err.message);}
 }
};

function setCadenceCeiling(fps){
 if(!Number.isFinite(fps))return;
 maxAdaptation=Math.min(3,Math.max(0,Math.ceil((fps-60)/20)));
 adaptation=Math.min(adaptation,maxAdaptation);
}

function retryStream(reason, upgrade=false){
 const level=upgrade?Math.max(0,adaptation-1):Math.min(adaptation+1,maxAdaptation);
 if(!upgrade&&++retries>6){
  reset();recovering=false;message(reason+' Reconnect to try again.');return;
 }
 restoreControl=restoreControl||$('control').checked;
 reset(true);recovering=true;adaptation=level;busy=true;
 $('connect').disabled=true;$('disconnect').disabled=false;
 setState('Reconnecting');
 message(upgrade?'Connection stable. Restoring the frame rate…':reason+' Resuming the stream…');
 retryTimer=setTimeout(()=>{busy=false;$('connectForm').requestSubmit();},upgrade?250:Math.min(8000,500*2**(retries-1)));
}

function watchFlow(){
 lastPong=performance.now();
 let lastFrame=lastPong,stableSince=lastPong,lastCheck=lastPong,previous=-1,refreshed=false;
 if(restoreControl){$('control').checked=true;restoreControl=false;}
 recovering=false;
 flowTimer=setInterval(()=>{
  const now=performance.now();
  const resumed=now-lastCheck>2500;
  lastCheck=now;
  if(document.hidden||resumed){lastPong=lastFrame=stableSince=now;return;}
  const frames=video.getVideoPlaybackQuality?.().totalVideoFrames||video.currentTime;
  if(frames!==previous){previous=frames;lastFrame=now;refreshed=false;}
  const sinceFrame=now-lastFrame,sincePong=now-lastPong;
  if(sinceFrame>2000||sincePong>2400||latency>400)stableSince=now;
  if(sinceFrame>3200&&!refreshed){send({type:'video-refresh'});refreshed=true;}
  if(sinceFrame>6500||sincePong>6500){retryStream('The stream or controls stopped responding.');return;}
  if(now-stableSince>25000){
   retries=0;
   if(adaptation>0)retryStream('',true);
  }
 },1000);
}


function waitForIce(session,timeout){
 if(session.iceGatheringState==='complete')return Promise.resolve(true);
 return new Promise(resolve=>{
  const finish=()=>{clearTimeout(timer);session.removeEventListener('icegatheringstatechange',changed);resolve(session.iceGatheringState==='complete');};
  const changed=()=>{if(session.iceGatheringState==='complete')finish();};
  const timer=setTimeout(finish,timeout);
  session.addEventListener('icegatheringstatechange',changed);changed();
 });
}
function fallbackToTunnel(session){
 if(pc!==session||session.connectionState==='connected')return;
 clearTimeout(rtcFallbackTimer);session.onconnectionstatechange=null;session.close();pc=null;channel=null;
 message('Direct connection unavailable. Opening the HTTPS tunnel…');connectTunnel();
}
async function hostStats(){
 const owner=sessionId;
 if(hostStatsRequest?.owner===owner)return;
 const request={owner};
 hostStatsRequest=request;
 try{
  const result=await api('status');if(owner!==sessionId)return;hostState=result;
  if(connected&&hostState.session_id&&hostState.session_id!==owner){reset();message('A new connection replaced this session.');return;}
  $('encoder').textContent=hostState.encoder==='h264_nvenc'?'NVENC':'CPU · x264';
  $('encodeTime').textContent=hostState.encode_ms+' ms · '+hostState.encode_fps+' FPS'+(hostState.gpu_encode_utilization!==null?' · GPU '+hostState.gpu_encode_utilization+' %':'');
  $('resolution').textContent=hostState.resolution||'Waiting for video…';
  $('codec').textContent=(hostState.encoder==='h264_nvenc'?'NVIDIA NVENC':'Software x264')+' / H.264 '+hostState.codec_profile;
  $('captureInfo').textContent=(hostState.source_resolution||'—')+' · '+hostState.capture_ms+' ms';
  $('hostInfo').textContent=hostState.cpu_percent+' % CPU · '+hostState.memory_mb+' MB';
  $('audioInfo').textContent=hostState.audio;
  $('frameInfo').textContent=hostState.source_skipped+' source frames skipped · '+hostState.pacing_missed+' missed deadlines';
  $('copyInfo').textContent=hostState.copy_path;$('padInfo').textContent=hostState.gamepad;
  $('errorInfo').textContent=hostState.errors.slice(-2).map(e=>e.time+' · '+e.message).join('\n');
  if(!hostState.control&&$('control').checked)stopControls(false);
  samples.push({at:new Date().toISOString(),host:hostState,commandRttMs:latency});if(samples.length>3600)samples.shift();
  if(hostState.session_exists===false&&connected){reset();message('The host PC ended the session.');}
 }catch(err){if(owner===sessionId)message(err.message);}
 finally{if(hostStatsRequest===request)hostStatsRequest=null;}
}
async function receiverStats(){
 if(!pc)return;
 const stats=await pc.getStats();
 for(const r of stats.values())if(r.type==='inbound-rtp'&&r.kind==='video'){
  let fps=r.framesPerSecond||0,mbps=0;
  if(lastStats){const dt=(r.timestamp-lastStats.timestamp)/1000;mbps=(r.bytesReceived-lastStats.bytesReceived)*8/dt/1e6;if(!fps)fps=(r.framesDecoded-lastStats.framesDecoded)/dt;}
  lastStats=r;
  $('fps').innerHTML=Math.round(fps)+' <small>FPS</small>';$('bitrate').innerHTML=mbps.toFixed(1)+' <small>Mb/s</small>';
  $('packetLoss').textContent='Packet loss: '+(r.packetsLost||0)+' · frames dropped: '+(r.framesDropped||0);
  const bar=document.createElement('i');bar.style.height=Math.max(1,Math.min(12,fps/10))+'px';$('spark').append(bar);if($('spark').children.length>25)$('spark').firstChild.remove();
 }
}
// Pointer, touch and keyboard policies live in controls.js for both transports.
$('gamepad').onchange=release;
function gamepad(){if(!connected||!transportConnected()||!hostState.control||!$('gamepad').checked||document.hidden||!navigator.getGamepads)return;const pad=[...navigator.getGamepads()].find(Boolean);if(pad)send({type:'gamepad',axes:[...pad.axes].slice(0,4),buttons:pad.buttons.map(b=>b.value)});}
function showDisplay(info){const d=info.display;if(!d?.width)return;$('displayHint').textContent=`Host display: ${d.width} × ${d.height} · ${d.refresh_hz} Hz. `+(d.width<3840?'Native 4K requires a 3840 × 2160 display in Windows.':'4K display available. Check the live frame rate.');}
$('export').onclick=()=>{const url=URL.createObjectURL(new Blob([JSON.stringify({receiver:lastStats,samples},null,2)],{type:'application/json'}));const a=document.createElement('a');a.href=url;a.download='remotecore-mesures.json';a.click();setTimeout(()=>URL.revokeObjectURL(url),1000);};
window.addEventListener('beforeunload',event=>{
 if(!connected&&!busy)return;
 event.preventDefault();event.returnValue='';
});
window.addEventListener('pagehide',event=>{
 release();
 if(!event.persisted){pc?.close();tunnelSocket?.close();commandSocket?.close();}
});

function isLocalAddress(host){
 return host==='localhost'||host==='[::1]'||/^(127\.|10\.|192\.168\.|169\.254\.)/.test(host)||/^172\.(1[6-9]|2\d|3[01])\./.test(host);
}
// Both elements consume the same timestamped MP4: video stays muted for iOS autoplay,
// while the existing audio element handles sound independently of video permission.
function mp4Player(element,mime,onFailure){
 const Source=[window.MediaSource,window.ManagedMediaSource].find(s=>s?.isTypeSupported(mime));
 if(!Source||!Source.isTypeSupported(mime))throw new Error('H.264 streaming requires a recent browser (iOS 17.1 or later on iPhone).');
 let current,closed=false,header,history=[],historyBytes=0;
 function build(){
  if(current){current.closed=true;URL.revokeObjectURL(current.url);}
  const media=new Source(),url=URL.createObjectURL(media);
  const generation=current={media,url,buffer:null,queue:[],queued:0,closed:false,boot:true};
  element.disableRemotePlayback=true;element.srcObject=null;element.src=url;element.playbackRate=1;
  function pump(){
   const buffer=generation.buffer;if(closed||generation.closed||!buffer||buffer.updating||media.readyState!=='open')return;
   try{
    if(buffer.buffered.length){
     const start=buffer.buffered.start(0),end=buffer.buffered.end(buffer.buffered.length-1);
     if(end>start)try{media.setLiveSeekableRange?.(start,end);}catch{}
     if(generation.boot&&end-start>.15){generation.boot=false;if(start>element.currentTime+.05)element.currentTime=Math.max(start,end-(appleMobile?.35:.1));element.play().catch(()=>{});}
     if(element===video&&!appleMobile)followLiveEdge(element);
     if(element.currentTime>8&&start<element.currentTime-8){buffer.remove(0,element.currentTime-5);return;}
    }
    if(generation.queue.length){const next=generation.queue.shift();generation.queued-=next.byteLength;buffer.appendBuffer(next);}
   }catch(e){if(!generation.closed)onFailure(e);}
  }
  generation.pump=pump;
  media.addEventListener('sourceopen',()=>{
   if(closed||generation.closed||generation.buffer)return;
   try{
    media.duration=Infinity;generation.buffer=media.addSourceBuffer(mime);
    generation.buffer.addEventListener('updateend',pump);
    generation.buffer.addEventListener('error',()=>{if(!generation.closed)onFailure(new Error('Could not decode the stream.'));});
    pump();element.play().catch(()=>{});
   }catch(e){if(!generation.closed)onFailure(e);}
  });
  media.addEventListener('startstreaming',()=>{pump();element.play().catch(()=>{});});
 }
 function enqueue(data){
  current.queued+=data.byteLength;
  if(current.queued>8*1024*1024){onFailure(new Error('The connection is too slow for this bitrate. Lower the bitrate and reconnect.'));return;}
  current.queue.push(data);current.pump();
 }
 build();
 return {append(data){
   if(closed||!data.byteLength)return;
   if(!header)header=data;
   else{
    history.push({data,at:performance.now()});historyBytes+=data.byteLength;
    while(history.length>1&&(performance.now()-history[0].at>3000||historyBytes>6*1024*1024))historyBytes-=history.shift().data.byteLength;
   }
   enqueue(data);
  },recover(){if(closed||!header)return;build();enqueue(header);for(const chunk of history)enqueue(chunk.data);},
  close(){closed=true;current.closed=true;current.queue=[];history=[];header=null;element.pause();element.removeAttribute('src');element.load();URL.revokeObjectURL(current.url);}};
}
function connectTunnel(){
 $('connect').disabled=true;$('disconnect').disabled=false;
 for(const id of ['profile','audio','quality','bandwidth','inspect','compatibility'])$(id).disabled=true;
 if(!gameCapable&&!(window.ManagedMediaSource||window.MediaSource))throw new Error('Update Safari to connect over the internet (iOS 17.1 or later).');
 const socket=new WebSocket(`${location.protocol==='https:'?'wss:':'ws:'}//${location.host}/api/stream?page=${nexusPage}`);
 tunnelSocket=socket;socket.binaryType='arraybuffer';let ready=false,received=0,previousBytes=0,previousFrames=0;
 const identity=sessionId;
 const gameAttempt=gameCapable;
 const failed=(err,retry=true)=>{
  if(tunnelSocket!==socket)return;
  if(retry&&gameAttempt&&gameCapable){
   gameCapable=false;reset(true);sessionId=identity;busy=true;$('connect').disabled=true;
   message('Gaming decoder unavailable. Switching to the compatible player…');
   try{connectTunnel();}catch(error){reset();message(error.message);}return;
  }
  if(retry&&(ready||recovering)){retryStream(err.message);return;}
  reset();recovering=false;message(err.message);
 };
 const timeout=setTimeout(()=>failed(new Error('The tunnel is not responding. Check the Cloudflare link and the host PC.')),25000);
 socket.onopen=()=>socket.send(JSON.stringify({client_id:identity,adaptation,renderer:gameAttempt?'webcodecs':'mse',video_profile:window.gameMedia?.codecProfile,prepare_desktop:requestedDesktopSetup,profile:$('profile').value,audio:$('audio').checked,
  compatibility:$('compatibility').checked?'safari':null,quality:$('quality').value||null,bitrate_mbps:$('bandwidth').value||null}));
 socket.onmessage=e=>{
  if(tunnelSocket!==socket||sessionId!==identity)return;
  if(e.data instanceof ArrayBuffer){received+=e.data.byteLength;for(const player of tunnelPlayers)player.append(e.data);return;}
  try{
   const data=JSON.parse(e.data);
   if(data.type==='error'){clearTimeout(timeout);failed(new Error(data.message),data.retryable===true);return;}
   if(data.type==='pong'){lastPong=performance.now();latency=performance.now()-data.at;$('latency').innerHTML=Math.round(latency)+' <small>ms</small>';return;}
   if(data.type!=='ready'||ready)return;
   if(data.session_id!==identity)throw new Error('This session was replaced.');
   clearTimeout(timeout);ready=true;
   setCadenceCeiling(data.fps_ceiling);
   gameTunnel=data.mode==='webcodecs';
   tunnelPlayers=[gameTunnel?window.gameMedia.player(data,failed):mp4Player(video,data.mime,failed)];
   if(data.audio&&!gameTunnel){remoteAudio.muted=false;tunnelPlayers.push(mp4Player(remoteAudio,data.mime,failed));}
   channel={readyState:'open',get bufferedAmount(){return socket.bufferedAmount;},send:value=>socket.send(value)};
   connectCommandSocket(identity,channel);
   lastTransport='tunnel';connected=true;busy=false;setState(gameTunnel?'Connected · WebCodecs Gaming':'Connected · HTTPS tunnel',true);
   message(`Desktop connected over HTTPS · ${data.width} × ${data.height} · ${data.fps} FPS.`+(data.audio?'':' Audio unavailable.'));
   video.style.display='block';$('empty').style.display='none';
   $('control').disabled=false;$('gamepad').disabled=!window.isSecureContext;
   poll=setInterval(hostStats,1000);hostStats();pingTimer=setInterval(()=>send({type:'ping',at:performance.now()}),500);gamepadTimer=setInterval(gamepad,50);
   playbackTimer=setInterval(()=>{
    if(!gameTunnel){
     followLiveEdge(video);
     if(data.audio&&remoteAudio.readyState>=2&&Math.abs(remoteAudio.currentTime-video.currentTime)>.12)remoteAudio.currentTime=video.currentTime;
     if(data.audio)remoteAudio.playbackRate=video.playbackRate;
    }
    playVideo();unlockAudio();
   },100);
   watchFlow();
   statsTimer=setInterval(()=>{
    const frames=video.getVideoPlaybackQuality?.().totalVideoFrames||0;
    $('fps').innerHTML=Math.max(0,frames-previousFrames)+' <small>FPS</small>';previousFrames=frames;
    $('bitrate').innerHTML=((received-previousBytes)*8/1e6).toFixed(1)+' <small>Mb/s</small>';previousBytes=received;
    $('packetLoss').textContent=gameTunnel?'WebCodecs · direct frames · HTTPS/TCP':'Transport: Secure WebSocket / TCP';
    if(performance.now()-lastReportAt>5000)reportClient('renderer');
   },1000);
    if(appleMobile)requestAnimationFrame(()=>screen.scrollIntoView({behavior:'smooth',block:'center'}));
  }catch(err){clearTimeout(timeout);failed(err);}
 };
 socket.onerror=()=>{clearTimeout(timeout);failed(new Error('Could not connect to the tunnel. Check the Cloudflare link.'));};
 socket.onclose=e=>{
  clearTimeout(timeout);
  if(tunnelSocket!==socket)return;
  if([4001,4003].includes(e.code)){reset();recovering=false;message('The session ended or was replaced.');}
  else failed(new Error('The tunnel connection was interrupted.'));
 };
}

function followLiveEdge(element,refresh=false){
 if(!element.buffered.length||element.seeking)return;
 const end=element.buffered.end(element.buffered.length-1),behind=end-element.currentTime;
 const now=performance.now(),threshold=appleMobile?1.5:.25,reserve=appleMobile?.35:.08;
 const canSeek=element._nexusSeekAt===undefined||now-element._nexusSeekAt>(appleMobile?5000:500);
 if(refresh||behind>threshold&&canSeek){element._nexusSeekAt=now;element.currentTime=Math.max(element.buffered.start(element.buffered.length-1),end-reserve);element.playbackRate=1;}
 else element.playbackRate=behind>(appleMobile?.45:.16)?(appleMobile?1.04:1.12):behind<.05?.98:1;
}

function connectCommandSocket(identity,fallback){
 const socket=new WebSocket(`${location.protocol==='https:'?'wss:':'ws:'}//${location.host}/api/control?page=${nexusPage}`);
 commandSocket=socket;
 socket.onopen=()=>socket.send(JSON.stringify({session_id:identity}));
 socket.onmessage=e=>{
  if(commandSocket!==socket||sessionId!==identity)return;
  try{
   const data=JSON.parse(e.data);
   if(data.type==='control-ready'&&data.session_id===identity)
    channel={readyState:'open',get bufferedAmount(){return socket.bufferedAmount;},send:value=>socket.send(value)};
   else if(data.type==='pong'){lastPong=performance.now();latency=performance.now()-data.at;$('latency').innerHTML=Math.round(latency)+' <small>ms</small>';}
  }catch{}
 };
 socket.onclose=()=>{if(commandSocket===socket&&sessionId===identity){channel=fallback;commandSocket=null;}};
}

$('inspect').onclick=async()=>{try{showDisplay(await api('status'));message('Host PC checked.');}catch(err){message(err.message);}};
$('desktopLogout').onclick=async()=>{
 try{await api('logout',{});reset();await releaseNexusPage();location.replace('/');}
 catch(err){message(err.message);}
};
window.addEventListener('load',async()=>{if(await nexusPresenceReady)$('connectForm').requestSubmit();});
