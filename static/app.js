function isCl(){const c=localStorage.classic;return c?c==='1':matchMedia('(hover:hover) and (pointer:fine)').matches;}
const $=s=>document.querySelector(s);
const S={v:'chat',a:(['main','all'].includes(localStorage.agent)?localStorage.agent:'main'),msgs:{},busy:{},ctl:false};
const ck=(b,a)=>{a=a||S.a;return a==='main'?b:b+':'+a;};
const isLog=c=>c.startsWith('logs'),isChat=c=>c.startsWith('chat');
const unr={};
let ws,retry=0;const pending=[];S.out=[];
const esc=s=>s.replace(/[&<>]/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;'}[c]));
const IMG=/\.(png|jpe?g|gif|webp|avif)$/i;
const fname=p=>p.split('/').pop().replace(/^\d{4}-\d\d-\d\d-(\d+-)?/,'');
const url=p=>'/api/file?path='+encodeURIComponent(p);
const hm=t=>new Date(t).toLocaleTimeString([],{hour:'numeric',minute:'2-digit'});
function fmt(t){const at=[];t=t.replace(/^\[attached: ([^\]\n]+)\]\n?/gm,(_,p)=>{at.push(p);return'';}).replace(/\n+$/,'');
  t=esc(t).replace(/```(?:\w+)?\n?([\s\S]*?)```/g,(_,c)=>`<pre><button type="button" class="cp">Copy</button><code>${c.replace(/\n$/,'')}</code></pre>`)
    .replace(/`([^`\n]+)`/g,'<code>$1</code>').replace(/\*\*([^*\n]+)\*\*/g,'<b>$1</b>');
  const cards=at.map(p=>{const n=fname(p);return `<a class="att" href="${url(p)}" target="_blank">${IMG.test(n)?`<img src="${url(p)}" loading="lazy">`:'📄 '}${esc(n)}</a>`;}).join('');
  return t+(cards?`<div class="atts">${cards}</div>`:'');}
function node(m){const d=document.createElement('div');
  if(isLog(m.channel)){d.className='log';d.innerHTML=`<time>${hm(m.ts)}</time>${esc(m.text)}`;return d;}
  d.className='msg '+m.role;d.innerHTML=fmt(m.text)+(m.role==='system'?'':`<time>${hm(m.ts)}</time>`);return d;}
const dkey=t=>new Date(t).toDateString();
function dlabel(t){const d=new Date(t),n=new Date(),y=new Date(n-864e5);
  if(d.toDateString()===n.toDateString())return'Today';if(d.toDateString()===y.toDateString())return'Yesterday';
  return d.toLocaleDateString([], {weekday:'long',month:'short',day:'numeric',year:d.getFullYear()===n.getFullYear()?undefined:'numeric'});}
function nodes(m,prev){const out=[];
  if(!prev||dkey(prev.ts)!==dkey(m.ts)){const d=document.createElement('div');d.className='divider';d.innerHTML='<span>'+dlabel(m.ts)+'</span>';out.push(d);}
  const n=node(m);
  if(prev&&isChat(m.channel)&&prev.role===m.role&&m.role!=='system'&&dkey(prev.ts)===dkey(m.ts)&&new Date(m.ts)-new Date(prev.ts)<180000){n.classList.add('cont');}
  out.push(n);return out;}
let pinned=true;
function pin(){const l=$('#list');l.scrollTop=l.scrollHeight;}
function render(){const scr=S.v==='screen';$('#agents').hidden=scr||S.v==='posts'||S.v==='emails'||S.v==='alerts'||S.v==='plan';
  $('#list').hidden=scr;$('#screen').hidden=!scr;$('#ctl').hidden=!scr;$('#kt').hidden=!scr;$('#kt').textContent=isCl()?'Classic ✓':'Classic';$('#form').hidden=S.v!=='chat';$('#chips').hidden=S.v!=='chat'||!pending.length;
  document.querySelectorAll('.tab').forEach(t=>t.classList.toggle('on',t.dataset.v===S.v));
  if(scr){const s=isCl()?'/vnc/vnc.html?autoconnect=1&resize=scale&path=websockify&view_only='+(S.ctl?'0':'1'):'/screen.html?v=2',f=$('#screen');if(f.dataset.s!==s){f.dataset.s=s;f.src=s;}return;}
  if(S.v==='posts'){loadPosts();return;}
  if(S.v==='emails'){loadEmails();return;}
  if(S.v==='alerts'){loadAlerts();return;}
  if(S.v==='plan'){loadPlan();return;}
  const l=$('#list'),K=ck(S.v),A=S.msgs[K]||[];l.innerHTML='';A.forEach((m,i)=>l.append(...nodes(m,A[i-1])));unread(0);if(S.v==='chat')S.out.filter(o=>o.agent===S.a).forEach(o=>l.append(onode(o)));pinned=true;pin();agentBar();}
function add(m){(S.msgs[m.channel]=S.msgs[m.channel]||[]).push(m);if(m.channel!==ck(S.v)){if(isChat(m.channel)&&m.role==='assistant'){const a=m.channel.split(':')[1]||'main';unr[a]=1;agentBar();}return;}const l=$('#list');
  const near=pinned,prev=S.msgs[m.channel][S.msgs[m.channel].length-2];l.append(...nodes(m,prev));if(near||m.role==='user'){pinned=true;pin();}else if(m.role!=='user')unread(1,true);}
function busy(a,b){S.busy[a]=b;const x=!!S.busy[S.a];$('#busy').hidden=!x;$('#stop').hidden=!x;agentBar();}
const NAMES={main:'Desk',dev:'Dev',jobs:'Jobs',photo:'Photo',research:'Research',all:'All'};
function agentBar(){const n=$('#agents');if(!n)return;n.innerHTML='';['main','all'].forEach(a=>{const b=document.createElement('button');b.className='ag'+(a===S.a?' on':'');b.textContent=NAMES[a]+(S.busy[a]?' …':'');if(unr[a]&&a!==S.a){const d=document.createElement('i');d.className='ud';b.append(d);}b.onclick=()=>{S.a=a;localStorage.agent=a;unr[a]=0;busy(a,!!S.busy[a]);render();};n.append(b);});}
function ctl(on){S.ctl=on;try{$('#screen').contentWindow.postMessage({desk:'view',viewOnly:!on},'*');}catch(e){}$('#ctl').textContent=on?'Hand back':'Take control';$('#ctl').classList.toggle('on',on);if(S.v==='screen')render();}
let hb,pong=0,rt;
function connect(){if(ws&&ws.readyState<=1)return;clearTimeout(rt);const w=new WebSocket((location.protocol==='https:'?'wss://':'ws://')+location.host+'/ws');ws=w;
  w.onopen=()=>{retry=0;pong=Date.now();$('#dot').classList.add('on');vis();clearInterval(hb);
    hb=setInterval(()=>{if(w.readyState!==1)return;if(Date.now()-pong>35000){w.close();return;}w.send(JSON.stringify({type:'ping'}));},15000);};
  w.onmessage=e=>{pong=Date.now();const d=JSON.parse(e.data);
    if(d.type==='init'){S.msgs=d.history;S.busy=d.busy||{};busy(S.a,!!S.busy[S.a]);S.ctl=!!d.control;ctl(S.ctl);render();flush();}
    else if(d.type==='msg')add(d);else if(d.type==='state')busy(d.agent||'main',d.busy);else if(d.type==='control')ctl(d.on);};
  w.onclose=()=>{if(ws!==w)return;clearInterval(hb);$('#dot').classList.remove('on');rt=setTimeout(connect,Math.min(1000*2**retry++,10000));};}
function vis(){if(ws&&ws.readyState===1)ws.send(JSON.stringify({type:'vis',visible:!document.hidden}));}
document.addEventListener('visibilitychange',()=>{vis();if(!document.hidden){if(ws&&ws.readyState===1)ws.send(JSON.stringify({type:'ping'}));retry=0;connect();}});
addEventListener('online',()=>{retry=0;connect();});addEventListener('pageshow',()=>{retry=0;connect();});
document.querySelectorAll('.tab').forEach(t=>t.onclick=()=>{S.v=t.dataset.v;render();});
$('#ctl').onclick=()=>fetch('/api/control',{method:'POST',headers:{'content-type':'application/json'},body:JSON.stringify({on:!S.ctl})});
$('#stop').onclick=()=>ws.send(JSON.stringify({type:'stop',agent:S.a}));
const inp=$('#input');
inp.addEventListener('input',()=>{inp.style.height='auto';inp.style.height=Math.min(inp.scrollHeight,140)+'px';});
inp.addEventListener('keydown',e=>{if(e.key==='Enter'&&!e.shiftKey&&!/Mobi|Android/i.test(navigator.userAgent)){e.preventDefault();$('#form').requestSubmit();}});
function trySend(o){if(!ws||ws.readyState!==1)return false;try{ws.send(JSON.stringify({type:'send',text:o.text,agent:o.agent}));return true;}catch(e){return false;}}
function onode(o){const d=document.createElement('div');d.className='msg user failed';d.dataset.oid=o.id;d.innerHTML=fmt(o.text)+'<time>Not sent · tap to retry</time>';d.onclick=()=>{if(trySend(o)){S.out=S.out.filter(x=>x!==o);d.remove();}else connect();};return d;}
function flush(){S.out.slice().forEach(o=>{if(trySend(o)){S.out=S.out.filter(x=>x!==o);const e=document.querySelector('[data-oid="'+o.id+'"]');if(e)e.remove();}});}
$('#form').onsubmit=e=>{e.preventDefault();let t=inp.value.trim();if(!t&&!pending.length)return;
  if(pending.length){t=pending.map(f=>`[attached: ${f.path}]`).join('\n')+(t?'\n'+t:'');pending.length=0;chips();}
  const o={id:Date.now()+Math.random(),text:t,agent:S.a};inp.value='';inp.style.height='auto';
  if(!trySend(o)){S.out.push(o);if(S.v==='chat'){$('#list').append(onode(o));pinned=true;pin();}if(!ws||ws.readyState>1)connect();}};
function chips(){const c=$('#chips');c.hidden=!pending.length;c.innerHTML='';
  pending.forEach((f,i)=>{const d=document.createElement('div');d.className='chip';
    d.innerHTML=(IMG.test(f.name)?`<img src="${url(f.path)}">`:'📄')+`<span>${esc(f.name)}</span><button type="button">×</button>`;
    d.querySelector('button').onclick=()=>{pending.splice(i,1);chips();};c.append(d);});}
$('#attach').onclick=()=>$('#file').click();
$('#file').onchange=e=>{const fs=[...e.target.files];e.target.value='';upl(fs);};
inp.addEventListener('paste',e=>{const fs=[...(e.clipboardData?e.clipboardData.files:[])];if(fs.length){e.preventDefault();upl(fs);}});
['pointerdown','mousedown'].forEach(t=>$('#send').addEventListener(t,e=>e.preventDefault()));
async function upl(fs){const b=$('#attach');
  for(const f of fs){b.classList.add('busy');try{const fd=new FormData();fd.append('file',f);
    const r=await fetch('/api/upload',{method:'POST',body:fd});if(!r.ok)throw new Error(r.status);pending.push(await r.json());chips();}
    catch(x){alert('Upload failed: '+x.message);}b.classList.remove('busy');}}
// push alerts
const b64u=s=>{s=s.replace(/-/g,'+').replace(/_/g,'/');s+='='.repeat((4-s.length%4)%4);return Uint8Array.from(atob(s),c=>c.charCodeAt(0));};
const post=(u,b)=>fetch(u,{method:'POST',headers:{'content-type':'application/json'},body:b?JSON.stringify(b):undefined});
async function pushState(){if(!('PushManager' in window)){$('#notify').hidden=true;return;}
  const reg=await navigator.serviceWorker.ready,sub=await reg.pushManager.getSubscription(),on=!!sub&&Notification.permission==='granted';
  $('#notify').textContent=on?'🔔':'🔕';if(on)post('/api/push/subscribe',sub);}
$('#notify').onclick=async()=>{try{
  if(Notification.permission!=='granted'&&await Notification.requestPermission()!=='granted'){alert('Notifications are blocked for this site.');return;}
  const reg=await navigator.serviceWorker.ready;let sub=await reg.pushManager.getSubscription();
  if(!sub){const {key}=await (await fetch('/api/push/key')).json();sub=await reg.pushManager.subscribe({userVisibleOnly:true,applicationServerKey:b64u(key)});}
  await post('/api/push/subscribe',sub);await post('/api/push/test');pushState();}catch(e){alert('Could not enable alerts: '+e.message);}};
if('serviceWorker' in navigator){navigator.serviceWorker.register('/sw.js');pushState();}
connect();

async function loadPosts(){const l=$('#list');let P=[];try{P=await (await fetch('/api/posts'+(S.arch?'?archive=1':''))).json();}catch(e){}
  if(S.v!=='posts')return;l.innerHTML='';const dr=P.filter(p=>p.status==='draft');$('#pc').textContent=dr.length?' '+dr.length:'';
  if(dr.length>1&&!S.arch){const b=document.createElement('button');b.className='pa';b.textContent='Approve all '+dr.length+' drafts';b.onclick=async()=>{await fetch('/api/posts/approve-all',{method:'POST'});loadPosts();};l.append(b);}
  {const t=document.createElement('button');t.className='pa';t.textContent=S.arch?'Back to queue':'Archive';t.onclick=()=>{S.arch=!S.arch;loadPosts();};l.append(t);}
  if(!P.length)l.innerHTML+='<div class="log">'+(S.arch?'Archive is empty.':'No posts queued.')+'</div>';
  P.forEach(p=>{const c=document.createElement('div');c.className='card '+p.status;
    const when=p.scheduled_at?new Date(p.scheduled_at).toLocaleString([], {weekday:'short',month:'short',day:'numeric',hour:'numeric',minute:'2-digit'}):'unscheduled';
    const isR=(p.note||'').includes('[reel]');c.innerHTML=(isR&&p.link?'<video controls playsinline preload="metadata" style="width:100%;max-height:60vh;border-radius:8px" poster="/api/post-image?thumb=1&path='+encodeURIComponent(p.images[0]||'')+'" src="/api/post-video?path='+encodeURIComponent(p.link)+'"></video>':'')+(isR?'':'<div class="ph">'+p.images.map(i=>'<img loading="lazy" decoding="async" src="/api/post-image?thumb=1&path='+encodeURIComponent(i)+'">').join('')+'</div>')+
      '<div class="meta">'+(isR?'REEL · facebook + instagram':p.platforms.join(' + '))+' · '+when+' · <b>'+p.status+'</b>'+(p.images.length?' · '+p.images.length+' photos':'')+'</div>'+
      '<div class="cap">'+esc(p.caption)+'</div>'+(p.note?'<div class="meta">'+esc(p.note)+'</div>':'')+(p.result?'<div class="meta">'+esc(p.result)+'</div>':'');
    const bar=document.createElement('div');bar.className='bar';
    const mk=(t,a,cls)=>{const b=document.createElement('button');b.textContent=t;if(cls)b.className=cls;b.onclick=async()=>{await fetch('/api/posts/'+p.id+'/'+a,{method:'POST'});loadPosts();};bar.append(b);};
    if(p.status==='draft'){mk('Approve','approve','pa');mk('Reject','skip');}else if(p.status==='approved'){mk('Unapprove','unapprove');mk('Reject','skip');}
    if(bar.children.length)c.append(bar);l.append(c);});}
fetch('/api/posts').then(r=>r.json()).then(P=>{const n=P.filter(p=>p.status==='draft').length;$('#pc').textContent=n?' '+n:'';}).catch(()=>{});

$('#list').addEventListener('scroll',()=>{const l=$('#list');pinned=l.scrollHeight-l.scrollTop-l.clientHeight<80;},{passive:true});
$('#list').addEventListener('load',()=>{if(pinned)pin();},true);

// viewport keyboard-fit removed: it interfered with the hand-tuned composer offset (#form padding)

// unread pill + older history
let un=0;function unread(n,inc){un=inc?un+n:n;const p=$('#newpill');if(p){p.hidden=!un||pinned;p.textContent=un+' new ↓';}}
const pill=document.createElement('button');pill.id='newpill';pill.hidden=true;pill.onclick=()=>{pinned=true;pin();unread(0);};document.body.append(pill);
$('#list').addEventListener('scroll',()=>{if(pinned)unread(0);},{passive:true});
const more={};let loadingOld=false;
async function older(){const ch=ck(S.v);if(S.v==='screen'||S.v==='posts'||S.v==='emails'||S.v==='alerts'||S.v==='plan'||more[ch]===false||loadingOld||!(S.msgs[ch]||[]).length)return;loadingOld=true;
  try{const first=S.msgs[ch][0],r=await fetch('/api/history?channel='+ch+'&before='+first.id+'&limit=60');const rows=await r.json();
    if(rows.length<60)more[ch]=false;if(!rows.length||ck(S.v)!==ch)return;
    S.msgs[ch]=rows.concat(S.msgs[ch]);const l=$('#list'),h=l.scrollHeight,t=l.scrollTop;
    l.innerHTML='';S.msgs[ch].forEach((m,i)=>l.append(...nodes(m,S.msgs[ch][i-1])));if(S.v==='chat')S.out.filter(o=>o.agent===S.a).forEach(o=>l.append(onode(o)));
    l.scrollTop=t+(l.scrollHeight-h);}catch(e){}finally{loadingOld=false;}}
$('#list').addEventListener('scroll',()=>{const l=$('#list');if(l.scrollTop<120)older();},{passive:true});
// app icon badge
const clearBadge=()=>{if(navigator.clearAppBadge)navigator.clearAppBadge().catch(()=>{});if(navigator.serviceWorker&&navigator.serviceWorker.controller)navigator.serviceWorker.controller.postMessage('clear');};
document.addEventListener('visibilitychange',()=>{if(!document.hidden)clearBadge();});clearBadge();
// rotation: iOS can leave a stale scale/scroll offset; reset and re-pin
function rot(){document.activeElement&&document.activeElement.blur&&document.activeElement.blur();scrollTo(0,0);
  const h=document.documentElement;h.style.display='none';void h.offsetHeight;h.style.display='';if(pinned)pin();}
addEventListener('orientationchange',()=>{setTimeout(rot,50);setTimeout(rot,400);});

$('#kt').onclick=()=>{localStorage.classic=isCl()?'0':'1';const f=$('#screen');f.dataset.s='';render();};

$('#screen').addEventListener('load',()=>{try{$('#screen').contentWindow.postMessage({desk:'view',viewOnly:!S.ctl},'*');}catch(e){}});
addEventListener('message',e=>{const d=e.data||{};if(d.desk==='fs')document.body.classList.toggle('fs');else if(d.desk==='ctl')$('#ctl').click();else if(d.desk==='unscroll')scrollTo(0,0);});

async function loadAlerts(){const l=$('#list');let N=[];try{N=await (await fetch('/api/notifications')).json();}catch(e){}
  if(S.v!=='alerts')return;l.innerHTML='';
  if(!N.length)l.innerHTML='<div class="log">No alerts yet.</div>';
  N.forEach(n=>{const d=document.createElement('div');d.className='log';d.style.opacity=n.seen?'.6':'1';
    d.textContent=new Date(n.at).toLocaleString([],{month:'short',day:'numeric',hour:'numeric',minute:'2-digit'})+' · '+n.title+': '+n.body;l.append(d);});
  if(N.some(n=>!n.seen)){await fetch('/api/notifications/seen',{method:'POST'});$('#nc').textContent='';}}
function alertBadge(){fetch('/api/notifications').then(r=>r.json()).then(N=>{const n=N.filter(x=>!x.seen).length;$('#nc').textContent=n?' '+n:'';}).catch(()=>{});}
alertBadge();setInterval(alertBadge,60000);

async function loadPlan(){const l=$('#list');let t='';try{t=(await (await fetch('/api/plan')).json()).text;}catch(e){t='Could not load plan.';}
  if(S.v!=='plan')return;l.innerHTML='';const d=document.createElement('div');d.className='log';d.style.whiteSpace='pre-wrap';d.style.lineHeight='1.5';
  d.textContent=t+'\n\n(Comment on the plan in the All channel; the plan file is ~/Documents/marketing-plan.md.)';l.append(d);}

async function loadEmails(){const l=$('#list');let E=[];try{E=await (await fetch('/api/emails'+(S.earch?'?archive=1':''))).json();}catch(e){}
  if(S.v!=='emails')return;l.innerHTML='';
  {const t=document.createElement('button');t.className='pa';t.textContent=S.earch?'Back to queue':'Sent / skipped';t.onclick=()=>{S.earch=!S.earch;loadEmails();};l.append(t);}
  if(!E.length)l.innerHTML+='<div class="log">'+(S.earch?'Nothing sent yet.':'No emails queued.')+'</div>';
  E.forEach(e=>{const c=document.createElement('div');const held=(e.note||'').includes('HOLD');c.className='card '+e.status+(held?' failed':'');
    const when=e.scheduled_at?new Date(e.scheduled_at).toLocaleString([], {weekday:'short',month:'short',day:'numeric',hour:'numeric',minute:'2-digit'}):'needs a decision';
    c.innerHTML='<div class="meta">To '+esc(e.to_name||'')+' &lt;'+esc(e.to_email)+'&gt; · '+when+' · <b>'+e.status+'</b></div><div class="cap"><b>'+esc(e.subject)+'</b>\n'+esc(e.body.split('\n').slice(0,3).join('\n'))+'…</div>'+(e.note?'<div class="meta">'+esc(e.note)+'</div>':'')+(e.result&&e.status==='failed'?'<div class="meta">'+esc(e.result)+'</div>':'');
    const bar=document.createElement('div');bar.className='bar';
    const mk=(t,a,cls)=>{const b=document.createElement('button');b.textContent=t;if(cls)b.className=cls;b.onclick=async()=>{await fetch('/api/emails/'+e.id+'/'+a,{method:'POST'});loadEmails();};bar.append(b);};
    if(e.status==='draft'||e.status==='failed'){mk(held?'Send anyway':'Approve','approve','pa');mk('Skip','skip');}else if(e.status==='approved'){mk('Unapprove','unapprove');mk('Skip','skip');}
    if(bar.children.length)c.append(bar);l.append(c);});}

document.addEventListener('click',async e=>{const b=e.target.closest&&e.target.closest('.cp');if(!b)return;const t=b.parentNode.querySelector('code').textContent;
  try{await navigator.clipboard.writeText(t);}catch(_){const a=document.createElement('textarea');a.value=t;a.style.cssText='position:fixed;opacity:0';document.body.append(a);a.select();try{document.execCommand('copy');}catch(_){}a.remove();}
  b.textContent='Copied';setTimeout(()=>b.textContent='Copy',1500);});
