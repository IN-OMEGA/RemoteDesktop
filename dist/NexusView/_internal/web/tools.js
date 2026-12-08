'use strict';
(()=>{
 const svg=body=>`<svg viewBox="0 0 24 24" aria-hidden="true" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round">${body}</svg>`;
 const icons={camera:svg('<path d="M4 6h4l2-3h4l2 3h4v14H4z"/><circle cx="12" cy="12" r="4"/>'),record:svg('<circle cx="12" cy="12" r="8"/><circle cx="12" cy="12" r="3" fill="currentColor"/>'),cmd:svg('<rect x="2" y="4" width="20" height="16" rx="2"/><path d="m6 9 3 3-3 3m6 0h5"/>'),classroom:'<svg viewBox="0 0 24 24" aria-hidden="true"><rect x="1" y="2" width="22" height="20" rx="2" fill="#f6bf26"/><path fill="#0f9d58" d="M3 4h18v15H3z"/><circle cx="12" cy="10" r="2.1" fill="white"/><path d="M8 17v-2a4 3 0 0 1 8 0v2" fill="white"/><path d="M5 14h3v3H5zm11 0h3v3h-3" fill="#a6e3bc"/></svg>',hide:svg('<path d="m9 5 7 7-7 7"/>'),stop:svg('<rect x="6" y="6" width="12" height="12" rx="1"/>')};
 const dock=document.createElement('aside');dock.className='session-tools';dock.setAttribute('aria-label','Outils de session');
 dock.innerHTML=`<button type="button" id="toolCapture" title="Screenshot" aria-label="Screenshot">${icons.camera}</button><button type="button" id="toolRecord" title="Record screen" aria-label="Record screen">${icons.record}</button><button type="button" id="toolCmd" title="Open Command Prompt on the remote PC" aria-label="Open Command Prompt on the remote PC">${icons.cmd}</button><button type="button" id="toolClassroom" title="Open Google Classroom in Chrome" aria-label="Open Google Classroom in Chrome">${icons.classroom}</button><button type="button" id="toolHide" title="Hide toolbar (Ctrl+.)" aria-label="Hide toolbar">${icons.hide}</button>`;
 const menu=document.createElement('div');menu.className='tool-menu';menu.hidden=true;
 const toast=document.createElement('div');toast.className='tool-toast';toast.hidden=true;toast.setAttribute('role','status');
 viewer.append(dock,menu,toast);
 const refresh=document.createElement('button');refresh.type='button';refresh.id='toolVideoRefresh';
 refresh.title='Refresh video';refresh.setAttribute('aria-label',refresh.title);
 refresh.innerHTML=svg('<path d="M20 11a8 8 0 1 0-2 6M20 4v7h-7"/>');
 dock.insertBefore(refresh,$('toolHide'));
 refresh.addEventListener('mousedown',e=>e.preventDefault());
 refresh.onclick=()=>window.playbackGuard?.refreshVideo();
 const keyboardButton=document.createElement('button');keyboardButton.type='button';keyboardButton.id='toolKeyboard';keyboardButton.title='Backlit keyboard';keyboardButton.setAttribute('aria-label','Backlit keyboard');
 keyboardButton.innerHTML=svg('<rect x="2" y="5" width="20" height="14" rx="2"/><path d="M5 9h1m3 0h1m3 0h1m3 0h1M5 12h1m3 0h1m3 0h1m3 0h1M7 16h10"/>');
 dock.insertBefore(keyboardButton,$('toolCmd'));keyboardButton.onclick=()=>window.neonKeyboard?.toggle();
 const taskbar=document.createElement('button');
 taskbar.type='button';taskbar.id='toolTaskbar';taskbar.title='Keep the Windows taskbar visible';
 taskbar.setAttribute('aria-label',taskbar.title);
 taskbar.innerHTML=svg('<rect x="2" y="4" width="20" height="16" rx="2"/><path d="M2 15h20m-16 2.5h.01m3 0h.01"/>');
 dock.insertBefore(taskbar,$('toolHide'));
 taskbar.onclick=async()=>{
  taskbar.disabled=true;
  try{
   const {taskbar_locked:locked}=await api('action',{action:'taskbar-toggle'});
   taskbar.setAttribute('aria-pressed',String(locked));
   notify(locked?'The taskbar is now always visible.':'Taskbar auto-hide enabled.');
  }catch(err){error(err);}
  finally{taskbar.disabled=false;}
 };
 const revert=document.createElement('button');
 revert.type='button';revert.id='toolRevert';revert.title='Windows display scaling';
 revert.setAttribute('aria-label',revert.title);
 revert.innerHTML=svg('<rect x="3" y="4" width="18" height="14" rx="2"/><path d="M8 21h8m-4-3v3m-4-9 3-3v2h5m-5 3-3-2 3-3"/>');
 dock.insertBefore(revert,$('toolHide'));
 revert.onclick=()=>{
  if(!connected)return;
  menu.replaceChildren();
  for(const scale of [100,125,150]){
   const button=document.createElement('button');button.type='button';button.textContent=scale+'%';
   button.onclick=async()=>{
    menu.hidden=true;
    revert.disabled=true;
    try{
     const applied=await api('action',{action:'set-scale',scale});
     notify(`Windows display scaling: ${applied.scale}%.`);
    }catch(err){error(err);}
    finally{revert.disabled=false;screen.focus({preventScroll:true});}
   };
   menu.append(button);
  }
  menu.hidden=false;
 };
 dock.id='sessionTools';
 $('toolHide').setAttribute('aria-keyshortcuts','Control+.');
 let toastTimer,selection=null,recording=null,downloadUrl,shortcutKey=null;
 function fullscreen(){return document.fullscreenElement===viewer||viewer.classList.contains('expanded');}
 function notify(text){message(text);toast.textContent=text;toast.hidden=false;toast.classList.remove('download-ready');clearTimeout(toastTimer);toastTimer=setTimeout(()=>toast.hidden=true,4000);}
 function error(err){notify(err.message||String(err));}
 function syncTools(){
  dock.hidden=!toolsAvailable()||!viewer.classList.contains('tools-open');
  if(dock.hidden)menu.hidden=true;
 }
 function hideTools(){
  viewer.classList.remove('tools-open');
  syncTools();screen.focus({preventScroll:true});
 }
 function showTools(){
  viewer.classList.add('tools-open');syncTools();
 }
 $('toolHide').onclick=hideTools;
 function toolsAvailable(){return fullscreen()||viewer.classList.contains('tools-available');}
 function fitToolsToViewport(){
  const bounds=viewer.getBoundingClientRect(),viewport=window.visualViewport;
  const right=viewport?viewport.offsetLeft+viewport.width:window.innerWidth;
  const bottom=viewport?viewport.offsetTop+viewport.height:window.innerHeight;
  viewer.style.setProperty('--tools-right-shift',Math.max(0,bounds.right-right)+'px');
  viewer.style.setProperty('--tools-bottom-shift',Math.max(0,bounds.bottom-bottom)+'px');
 }
 window.addEventListener('keydown',e=>{
  const period=e.key==='.'||(!e.shiftKey&&e.code==='Period');
  if(!toolsAvailable()||!e.ctrlKey||e.altKey||e.metaKey||!period)return;
  e.preventDefault();e.stopImmediatePropagation();
  shortcutKey=e.code;
  if(!e.repeat&&!selection){
   if(dock.hidden)showTools();else hideTools();
  }
 },true);
 window.addEventListener('keyup',e=>{
  if(shortcutKey!==e.code)return;
  shortcutKey=null;
  e.preventDefault();e.stopImmediatePropagation();
 },true);
 window.addEventListener('blur',()=>{shortcutKey=null;});
 function choose(kind){
  if(!connected||!video.videoWidth)return;
  if(kind==='record'&&recording){stopRecording();return;}
  menu.replaceChildren();menu.hidden=false;
  for(const [label,region] of [['Entire screen',false],['Select an area',true]]){
   const button=document.createElement('button');button.type='button';button.textContent=label;
   button.onclick=()=>{menu.hidden=true;const action=rect=>Promise.resolve(kind==='capture'?capture(rect):startRecording(rect)).then(()=>screen.focus({preventScroll:true})).catch(error);if(region)selectRegion(action);else action({x:0,y:0,w:1,h:1});};menu.append(button);
  }
 }
 $('toolCapture').onclick=()=>choose('capture');$('toolRecord').onclick=()=>choose('record');
 for(const [id,action] of [['toolCmd','cmd'],['toolClassroom','classroom']])$(id).onclick=async()=>{
  try{await api('action',{action});screen.focus({preventScroll:true});}catch(err){error(err);}
 };
 document.addEventListener('pointerdown',e=>{if(!menu.contains(e.target)&&!dock.contains(e.target))menu.hidden=true;},true);
 function download(blob,extension,prefix){
  const url=URL.createObjectURL(blob),link=document.createElement('a');link.href=url;link.download=`Nexus-${prefix}-${new Date().toISOString().replace(/[:.]/g,'-')}.${extension}`;if(downloadUrl)URL.revokeObjectURL(downloadUrl);
  downloadUrl=url;link.textContent='Download file';
  toast.replaceChildren(link);toast.hidden=false;toast.classList.add('download-ready');
  clearTimeout(toastTimer);link.click();
  toastTimer=setTimeout(()=>{toast.hidden=true;URL.revokeObjectURL(url);if(downloadUrl===url)downloadUrl=null;},60000);
 }
 function frameCanvas(rect){
  if(!video.videoWidth||video.readyState<2)throw new Error('The remote desktop has not sent a video frame yet.');
  const canvas=document.createElement('canvas');canvas.width=Math.max(2,Math.round(rect.w*video.videoWidth));canvas.height=Math.max(2,Math.round(rect.h*video.videoHeight));
  const context=canvas.getContext('2d',{alpha:false});
  const draw=()=>context.drawImage(video,rect.x*video.videoWidth,rect.y*video.videoHeight,rect.w*video.videoWidth,rect.h*video.videoHeight,0,0,canvas.width,canvas.height);
  draw();return {canvas,draw};
 }
 async function capture(rect){
  const {canvas}=frameCanvas(rect);
  const blob=await new Promise((resolve,reject)=>canvas.toBlob(value=>value?resolve(value):reject(new Error('Could not take a screenshot.')),'image/png'));
  download(blob,'png','capture');
 }
 function selectRegion(callback){
  cancelSelection();releaseLocalInput();
  const layer=document.createElement('div');layer.className='region-selector';layer.setAttribute('aria-label','Drag to select the capture area. Press Esc to cancel.');
  const box=document.createElement('div');box.className='region-box';layer.append(box);viewer.append(layer);
  let start;
  function point(e){const r=imageRect();if(!r)throw new Error('Video unavailable');return {x:Math.max(0,Math.min(1,(e.clientX-r.left)/r.width)),y:Math.max(0,Math.min(1,(e.clientY-r.top)/r.height))};}
  const rectangle=end=>({x:Math.min(start.x,end.x),y:Math.min(start.y,end.y),w:Math.abs(start.x-end.x),h:Math.abs(start.y-end.y)});
  layer.onpointerdown=e=>{e.preventDefault();e.stopPropagation();start=point(e);layer.setPointerCapture(e.pointerId);};
  layer.onpointermove=e=>{if(!start)return;e.preventDefault();const r=rectangle(point(e)),image=imageRect(),base=viewer.getBoundingClientRect();Object.assign(box.style,{left:(image.left-base.left+r.x*image.width)+'px',top:(image.top-base.top+r.y*image.height)+'px',width:r.w*image.width+'px',height:r.h*image.height+'px'});};
  layer.onpointerup=e=>{if(!start)return;e.preventDefault();e.stopPropagation();const rect=rectangle(point(e));cancelSelection();if(rect.w*video.videoWidth<8||rect.h*video.videoHeight<8){notify('Selection is too small.');return;}callback(rect);screen.focus({preventScroll:true});};
  selection={layer};
 }
 function cancelSelection(){selection?.layer.remove();selection=null;}
 document.addEventListener('keydown',e=>{if(selection&&e.code==='Escape'){e.preventDefault();e.stopImmediatePropagation();cancelSelection();}},true);
 async function startRecording(rect){
  if(recording)throw new Error('A recording is already in progress.');
  if(!window.MediaRecorder)throw new Error('This browser does not support recording.');
  const {canvas,draw}=frameCanvas(rect);
  if(!canvas.captureStream)throw new Error('Recording is unavailable in this browser.');
  const fps=Math.min(60,Math.max(15,Math.round(hostState.fps||30))),stream=canvas.captureStream(fps);
  // Reuse existing received tracks; never capture the controller's microphone or desktop.
  let sound=tunnelPlayers.find(player=>player.audioStream)?.audioStream||remoteAudio.srcObject;
  if(!sound&&remoteAudio.captureStream)try{sound=remoteAudio.captureStream();}catch{}
  for(const track of sound?.getAudioTracks?.()||[])stream.addTrack(track.clone());
  const mime=['video/mp4','video/webm;codecs=vp9','video/webm;codecs=vp8','video/webm'].find(t=>MediaRecorder.isTypeSupported(t));
  if(!mime){stream.getTracks().forEach(t=>t.stop());throw new Error('No supported recording format.');}
  let recorder;
  try{recorder=new MediaRecorder(stream,{mimeType:mime,videoBitsPerSecond:12_000_000});}catch(err){stream.getTracks().forEach(t=>t.stop());throw err;}
  const session={recorder,stream,chunks:[],bytes:0,draw,timer:null};recording=session;
  recorder.ondataavailable=e=>{if(e.data.size){session.chunks.push(e.data);session.bytes+=e.data.size;if(session.bytes>512*1024*1024){notify('Memory limit reached. The recording was downloaded.');stopRecording();}}};
  recorder.onstop=()=>{
   clearInterval(session.timer);stream.getTracks().forEach(t=>t.stop());
   if(recording===session)recording=null;
   $('toolRecord').innerHTML=icons.record;$('toolRecord').classList.remove('recording');$('toolRecord').title='Record screen';
   if(session.chunks.length)download(new Blob(session.chunks,{type:recorder.mimeType}),recorder.mimeType.includes('mp4')?'mp4':'webm','enregistrement');
  };
  recorder.onerror=e=>{error(e.error||new Error('Recording error'));stopRecording();};
  try{recorder.start(1000);}catch(err){recording=null;stream.getTracks().forEach(t=>t.stop());throw err;}
  session.timer=setInterval(()=>{if(video.readyState>=2)draw();},1000/fps);
  $('toolRecord').innerHTML=icons.stop;$('toolRecord').classList.add('recording');$('toolRecord').title='Stop and download';
  if(!stream.getAudioTracks().length&&$('audio').checked)notify('Recording started without sound because this browser cannot capture audio.');
 }
 function stopRecording(){if(recording&&recording.recorder.state!=='inactive')recording.recorder.stop();}
 function syncViewport(){fitToolsToViewport();syncTools();}
 window.addEventListener('resize',fitToolsToViewport);
 window.addEventListener('scroll',fitToolsToViewport,{passive:true});
 window.visualViewport?.addEventListener('resize',fitToolsToViewport);
 window.visualViewport?.addEventListener('scroll',fitToolsToViewport);
 document.addEventListener('fullscreenchange',syncViewport);
 new MutationObserver(syncViewport).observe(viewer,{attributes:true,attributeFilter:['class']});
 window.sessionTools={capture,startRecording,stopRecording,selectRegion,hideTools,
  setAvailable(available){viewer.classList.toggle('tools-available',available);syncViewport();},
  endSession(){
   stopRecording();cancelSelection();menu.hidden=true;
   viewer.classList.remove('tools-open','tools-available');
   syncTools();
  }
 };
 syncViewport();
})();
