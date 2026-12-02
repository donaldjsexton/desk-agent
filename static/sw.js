let unread=0;
self.addEventListener('message',e=>{if(e.data==='clear'){unread=0;if(navigator.clearAppBadge)navigator.clearAppBadge().catch(()=>{});}});
// Service worker: installable PWA + web push. No offline caching (everything is live and gated).
self.addEventListener('install',()=>self.skipWaiting());
self.addEventListener('activate',e=>e.waitUntil(self.clients.claim()));
self.addEventListener('fetch',e=>{const r=e.request,u=new URL(r.url);if(r.method==='GET'&&u.origin===location.origin&&(r.mode==='navigate'||/\.(js|css)$/.test(u.pathname)||u.pathname==='/'))e.respondWith(fetch(r,{cache:'no-cache'}).catch(()=>fetch(r)));});
self.addEventListener('push',e=>{let d={title:'Desk',body:''};try{d=e.data.json();}catch(_){if(e.data)d.body=e.data.text();}
  unread++;if(self.navigator&&navigator.setAppBadge)navigator.setAppBadge(unread).catch(()=>{});
  e.waitUntil(self.registration.showNotification(d.title||'Desk',{body:d.body,icon:'/icon-192.png',badge:'/icon-192.png',tag:'desk',renotify:true}));});
self.addEventListener('notificationclick',e=>{e.notification.close();
  e.waitUntil(clients.matchAll({type:'window',includeUncontrolled:true}).then(ws=>{for(const w of ws){if('focus' in w)return w.focus();}return clients.openWindow('/');}));});
