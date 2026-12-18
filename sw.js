const SHELL='wallaha-shell-v132-recovery';
const ASSETS=['/','/customer','/driver','/driver/settings','/store','/admin','/maps.js','/leaflet.js','/leaflet.css','/features.js','/catalog-import.js','/icon.svg','/icon-192.png','/icon-512.png'];
const PRODUCT_ASSET=/^\/(?:product-photo-[0-9]+\.jpg|product-illustration\/[0-9]+\.svg)$/;
self.addEventListener('install',event=>{
 event.waitUntil((async()=>{
  // A slow image or map must never keep an update waiting indefinitely.
  let timer;
  const controller=new AbortController();
  const preload=(async()=>{
   const response=await fetch('/customer',{cache:'reload',signal:controller.signal});
   if(response.ok)await (await caches.open(SHELL)).put('/customer',response);
  })().catch(()=>{});
  await Promise.race([preload,new Promise(resolve=>{timer=setTimeout(()=>{controller.abort();resolve()},8000)})]);
  clearTimeout(timer);
  // Update the network handler without reloading any open page or order.
  await self.skipWaiting();
 })());
});
self.addEventListener('activate',event=>event.waitUntil((async()=>{
 const keys=await caches.keys();
 const previous=keys.filter(key=>key.startsWith('wallaha-shell-')&&key!==SHELL);
 // Keep the preceding shell available to documents that are still open.
 await Promise.all(previous.slice(0,-1).map(key=>caches.delete(key)));
})()));
self.addEventListener('fetch',event=>{
 const request=event.request;
 if(request.method!=='GET'||request.url.includes('/api/'))return;
 const url=new URL(request.url);
 if(url.origin!==self.location.origin||(!ASSETS.includes(url.pathname)&&!PRODUCT_ASSET.test(url.pathname)))return;
 const customerNavigation=['/','/customer'].includes(url.pathname)&&(request.mode==='navigate'||url.searchParams.has('ui_revision'));
 const stableMapAsset=['/leaflet.js','/leaflet.css'].includes(url.pathname);
 const versionedScript=url.searchParams.has('v')&&/\.js$/.test(url.pathname);
 const controller=new AbortController(),timer=setTimeout(()=>controller.abort(),10000);
 const update=fetch(request,{signal:controller.signal,cache:'no-cache'})
  .then(response=>{
   // Clone before handing the streaming response to the page.
   return {response,copy:response.ok?response.clone():null};
  }).catch(()=>null).finally(()=>clearTimeout(timer));
 event.waitUntil(update.then(async result=>{
  if(!result?.copy)return;
  const cache=await caches.open(SHELL);
  await cache.put(versionedScript?request:new Request(url.origin+url.pathname),result.copy);
  if(PRODUCT_ASSET.test(url.pathname)){
   const keys=await cache.keys(),images=keys.filter(key=>PRODUCT_ASSET.test(new URL(key.url).pathname));
   for(const old of images.slice(0,Math.max(0,images.length-180)))await cache.delete(old);
  }
 }).catch(()=>{}));
 event.respondWith((async()=>{
  const matchOptions={ignoreSearch:stableMapAsset||!versionedScript};
  let cached;
  const lookup=(async()=>{
    try{return await (await caches.open(SHELL)).match(request,matchOptions)||await caches.match(request,matchOptions)}
    catch{return null}
  })();
  if(request.mode==='navigate' && ['/','/driver','/driver/settings','/customer'].includes(url.pathname)){
    const fresh=(await update)?.response;
    if(fresh && fresh.status<500)return fresh;
    cached=await Promise.race([lookup,new Promise(resolve=>setTimeout(resolve,1200))]);
    if(cached)return cached;
    // Keep recovery available when Android cleared the cache or storage failed.
    return new Response(`<!doctype html><html lang="ar" dir="rtl"><meta charset="utf-8">
      <meta name="viewport" content="width=device-width, initial-scale=1">
      <style>body{font:18px sans-serif;text-align:center;margin:25vh 20px}button{background:#b83800;color:white;font:inherit;border:none;border-radius:12px;padding:12px 24px}</style>
      <h2>تعذّر الاتصال بولعة</h2><p>هنحاول تاني لما يرجع الاتصال.</p>
      <button onclick="location.reload()">إعادة المحاولة</button>
      <script>
      let waiting=false,timer,delay=2500;
      async function reconnect(){
        if(waiting||document.hidden)return;
        clearTimeout(timer);waiting=true;
        const controller=new AbortController(),limit=setTimeout(()=>controller.abort(),6000);
        try{
          const response=await fetch('/health',{cache:'no-store',signal:controller.signal});
          if(response.ok&&(await response.json()).ok){location.reload();return}
        }catch{}finally{clearTimeout(limit);waiting=false}
        delay=Math.min(15000,delay*2);timer=setTimeout(reconnect,delay);
      }
      addEventListener('online',reconnect);
      document.addEventListener('visibilitychange',reconnect);
      timer=setTimeout(reconnect,delay);</script></html>`,
      {headers:{'Content-Type':'text/html; charset=utf-8','Cache-Control':'no-store'}});
  }
  cached=await lookup;
  if(customerNavigation){
    const fresh=(await update)?.response;
    if(fresh&&fresh.status<500)return fresh;
    return cached||fresh||Response.error();
  }
  if((versionedScript||stableMapAsset)&&cached)return cached;
  if(request.mode==='navigate'||/\.(?:js|css)$/.test(url.pathname)){
    const fresh=(await update)?.response;
    return (fresh?.status>=500&&cached?cached:fresh)||cached||Response.error();
  }
  return cached||(await update)?.response||Response.error();
 })());
});

self.addEventListener('push',event=>{
  let data;
  try{data=event.data.json()}catch{return}
  if(data?.type==='order-update'){
    if(!['merchant','customer'].includes(data.role)||!Number.isSafeInteger(data.order)||data.order<=0||typeof data.body!=='string')return;
    event.waitUntil(self.registration.showNotification('ولعه · تحديث الطلب',{
      body:data.body,icon:'/icon-192.png',tag:'update-'+data.role+'-'+data.order,renotify:true,
      data:{type:'order-update',role:data.role,order:data.order}
    }));
    return;
  }
  if(data?.type==='merchant-offer'){
    if(!Number.isSafeInteger(data.product)||data.product<=0||!Number.isSafeInteger(data.merchant)||data.merchant<=0
        ||typeof data.title!=='string'||typeof data.shop!=='string')return;
    event.waitUntil(self.registration.showNotification('ولعه · عرض جديد من '+data.shop,{
      body:data.title,icon:'/icon-192.png',tag:'merchant-offer-'+data.product,
      data:{merchant:data.merchant,product:data.product}
    }));
    return;
  }
  if(!data||!['customer','driver'].includes(data.role)||!Number.isSafeInteger(data.order)||data.order<=0)return;
  const sender=data.role==='customer'?'الطيار':'العميل';
  event.waitUntil(self.registration.showNotification('ولعه · رسالة من '+sender,{
    body:'رسالة جديدة في طلب #'+data.order+' · اضغط لفتح المحادثة',icon:'/icon-192.png',
    tag:'chat-'+data.role+'-'+data.order,renotify:true,data:{role:data.role,order:data.order}
  }));
});
self.addEventListener('notificationclick',event=>{
  const data=event.notification.data;
  if(data?.type==='order-update'){
    event.notification.close();
    const url=new URL(data.role==='merchant'?'/store':'/customer',self.location.origin);
    url.searchParams.set('order_update',String(data.order));
    event.waitUntil(clients.openWindow(url.href));
    return;
  }
  if(Number.isSafeInteger(data?.merchant)&&Number.isSafeInteger(data.product)){
    event.notification.close();
    const url=new URL('/customer',self.location.origin);
    url.searchParams.set('offer_product',String(data.product));
    url.searchParams.set('offer_store',String(data.merchant));
    event.waitUntil(clients.openWindow(url.href));
    return;
  }
  if(!data||!['customer','driver'].includes(data.role)||!Number.isSafeInteger(data.order))return;
  event.notification.close();
  const url=new URL('/'+data.role,self.location.origin);
  url.searchParams.set('chat_order',String(data.order));
  event.waitUntil(clients.openWindow(url.href));
});
