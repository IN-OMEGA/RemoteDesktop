'use strict';
const nexusPage=Array.from(crypto.getRandomValues(new Uint8Array(16)),byte=>byte.toString(16).padStart(2,'0')).join('');
const nexusPageHeaders={'X-Nexus-Page':nexusPage};
let resolveNexusPresence;
const nexusPresenceReady=new Promise(resolve=>{resolveNexusPresence=resolve;});

function releaseNexusPage(){
 return fetch('/api/presence/release',{method:'POST',body:nexusPage,keepalive:true}).catch(()=>{});
}

(()=>{
 if(document.body.dataset.duplicate==='duplicate'){
  // A reload can reach the host before the previous document releases its place.
  let remaining=4;
  async function retryNavigation(){
   try{
    const response=await fetch('/');
    if(response.ok){location.replace('/');return;}
    if(response.status===409&&--remaining>0)setTimeout(retryNavigation,300);
   }catch{}
  }
  setTimeout(retryNavigation,300);
  return;
 }
 const desktop=Boolean(document.getElementById('desktopLogout'));
 let pending=false,admitted=false,stopped=false,timer;
 function refuse(message,kicked){
  stopped=true;
  clearInterval(timer);
  resolveNexusPresence(false);
  if(kicked)window.close();
  const main=document.createElement('main');
  main.className='login-main';
  const panel=document.createElement('section');
  panel.className='panel login-panel';
  const title=document.createElement('h1');
  title.textContent='Access unavailable';
  const status=document.createElement('p');
  status.textContent=message;
  panel.append(title,status);
  if(!kicked){
   const retry=document.createElement('a');
   retry.href='/';
   retry.textContent='Try again';
   panel.append(retry);
  }
  main.append(panel);
  document.body.replaceChildren(main);
 }
 async function heartbeat(){
  if(pending||stopped)return;
  pending=true;
  try{
   const response=await fetch('/api/presence',{
    method:'POST',headers:{'Content-Type':'application/json'},
    body:JSON.stringify({
     page:nexusPage,
     screen:`${screen.width} × ${screen.height} · DPR ${devicePixelRatio}`,
     viewport:`${innerWidth} × ${innerHeight}`,
     timezone:Intl.DateTimeFormat().resolvedOptions().timeZone,
     platform:navigator.userAgentData?.platform||navigator.platform,
     browser:navigator.userAgentData?.brands?.filter(entry=>!/not/i.test(entry.brand)).map(entry=>`${entry.brand} ${entry.version}`).join(', '),
     device:`${navigator.maxTouchPoints||0} points tactiles`,
     network:navigator.connection?.effectiveType,
    }),
   });
   const data=await response.json();
   if(!response.ok){
    refuse(data.message||'Nexus View is unavailable.',data.reason==='kicked');
    return;
   }
   admitted=true;
   if(desktop&&!data.signed_in){
    stopped=true;
    resolveNexusPresence(false);
    await releaseNexusPage();
    location.replace('/');
    return;
   }
   resolveNexusPresence(true);
  }catch{
   if(!admitted)refuse('Could not reach Nexus View. Try again.',false);
  }finally{pending=false;}
 }
 timer=setInterval(heartbeat,5000);
 heartbeat();
 window.addEventListener('pagehide',()=>{
  if(admitted)navigator.sendBeacon('/api/presence/release',nexusPage);
 });
 window.addEventListener('pageshow',event=>{if(event.persisted)location.reload();});
 document.addEventListener('visibilitychange',()=>{if(!document.hidden)heartbeat();});
})();
