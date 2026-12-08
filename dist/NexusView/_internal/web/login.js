'use strict';
const loginForm=document.getElementById('login');
const loginStatus=document.getElementById('login-status');
const loginButton=loginForm.querySelector('button');
const examNotice=document.getElementById('exam-notice');
async function refreshExam(){
 try{
  const response=await fetch('/api/exam');
  if(!response.ok)return;
  const exam=await response.json();
  document.body.classList.toggle('exam-active',exam.blocked);
  examNotice.hidden=!exam.blocked;
  examNotice.textContent=exam.blocked?exam.message+' Administrators can sign in with the administrator password.':'';
 }catch{}
}
refreshExam();
setInterval(refreshExam,2000);
loginForm.addEventListener('submit',async event=>{
 event.preventDefault();
 if(!await nexusPresenceReady||loginButton.disabled)return;
 loginButton.disabled=true;
 loginStatus.removeAttribute('data-error');
 loginStatus.textContent='Signing in…';
 try{
  const response=await fetch('/api/login',{
   method:'POST',headers:{'Content-Type':'application/json',...nexusPageHeaders},
   body:JSON.stringify({username:loginForm.elements.username.value,password:loginForm.elements.password.value,name:loginForm.elements.name.value,mode:loginForm.elements.mode.value}),
  });
  if(!response.ok)throw new Error(await response.text());
  await releaseNexusPage();
  location.replace('/');
 }catch(error){
  loginStatus.setAttribute('data-error','');
  loginStatus.textContent=error instanceof TypeError?'Could not reach Nexus View. Try again.':error.message;
  loginButton.disabled=false;
 }
});
