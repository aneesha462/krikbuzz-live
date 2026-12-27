const version = 'krikbuzz-v1'
const shell = ['/','/app.js','/style.css','/views.js','/icons.js','/extras.js',
  '/400Regular.woff','/700Bold.woff','/stadium.webp','/india.svg','/australia.svg',
  '/app.webmanifest','/logo.svg','/icon192.png','/icon512.png']
self.addEventListener('install',e=>e.waitUntil(
  caches.open(version).then(cache=>cache.addAll(shell)).then(()=>self.skipWaiting())
))
self.addEventListener('activate',e=>e.waitUntil(
  caches.keys().then(keys=>Promise.all(keys.filter(k=>k.startsWith('krikbuzz-') && k!==version)
    .map(k=>caches.delete(k)))).then(()=>self.clients.claim())
))
self.addEventListener('fetch',e=>{
  const url=new URL(e.request.url)
  if (url.origin!==location.origin || e.request.method!=='GET' || !shell.includes(url.pathname)) return
  e.respondWith(fetch(e.request).then(response=>{
    if (response.ok) {
      const clone=response.clone()
      caches.open(version).then(cache=>cache.put(url.pathname,clone))
    }
    return response
  }).catch(()=>caches.match(url.pathname)))
})
self.addEventListener('push',e=>{
  const {title,body}=e.data.json()
  e.waitUntil(self.registration.showNotification(title,{body,icon:'/icon192.png',tag:'wicket'}))
})
self.addEventListener('notificationclick',e=>{
  e.notification.close()
  e.waitUntil(self.clients.openWindow('/'))
})
