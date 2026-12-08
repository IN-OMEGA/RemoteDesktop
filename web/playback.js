'use strict';
(()=>{
 let lastProgress=performance.now(),lastTime=0,lastRepair=0,repairs=0,callbackFrames=0,lastCallbackFrames=0;
 function frame(){callbackFrames++;video.requestVideoFrameCallback(frame);}
 if(video.requestVideoFrameCallback)video.requestVideoFrameCallback(frame);
 function reset(){lastProgress=performance.now();lastTime=0;repairs=0;lastCallbackFrames=callbackFrames;lastRepair=0;}
 function refreshVideo(){
  if(!connected||channel?.readyState!=='open')return;
  const now=performance.now();
  if(now-lastRepair<500&&lastRepair!==0)return;
  lastProgress=lastRepair=now;
  if(gameTunnel&&tunnelPlayers[0]){
   // Reset the video decoder while retaining the track and displayed frame.
   tunnelPlayers[0].recover();
  }else{
   send({type:'video-refresh'});
   if(tunnelSocket)followLiveEdge(video,true);
  }
  if(video.paused)video.play().catch(()=>{});
 }
 async function repair(){
  lastRepair=performance.now();lastProgress=lastRepair;repairs++;reportClient('video-recovery',String(repairs));
  send({type:'video-refresh'});
  if(gameTunnel){for(const player of tunnelPlayers)player.recover();await playVideo();return;}
  if(video.srcObject){
   const stream=video.srcObject;video.pause();video.srcObject=null;video.srcObject=stream;await playVideo();
  }else{
   for(const player of tunnelPlayers)player.recover();
   await playVideo();
  }
 }
 setInterval(()=>{
  if(!connected||document.hidden||!video.videoWidth){lastProgress=performance.now();return;}
  const progressed=video.requestVideoFrameCallback?callbackFrames!==lastCallbackFrames:video.currentTime>lastTime+.03;
  if(progressed){lastProgress=performance.now();lastTime=video.currentTime;lastCallbackFrames=callbackFrames;return;}
  if(performance.now()-lastProgress>2500&&performance.now()-lastRepair>6000)repair().catch(()=>{});
 },500);
 window.playbackGuard={reset,repair,refreshVideo};
})();
