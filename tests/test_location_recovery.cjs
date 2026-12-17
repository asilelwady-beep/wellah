const test=require('node:test'), assert=require('node:assert/strict'),vm=require('node:vm'),fs=require('node:fs');
const maps=fs.readFileSync('maps.js','utf8');
test('indoor fallback ignores stale fixes and releases the watch', async()=>{
 const timers={},bridge={postMessage(){}};
 let success,cleared;
 const ctx=vm.createContext({WallahaCustomerGps:bridge,setTimeout:(fn,n)=>timers[n]=fn,clearTimeout(){},
 navigator:{geolocation:{watchPosition(fn){success=fn;return 9},clearWatch(id){cleared=id}}}});
 vm.runInContext('let pendingAndroidCustomerGps;'+maps.slice(maps.indexOf('function validMapPoint'),maps.indexOf('function parseMapCoordinates'))+
 maps.slice(maps.indexOf('function getAndroidCustomerGps'),maps.indexOf('function clearMaps')),ctx);
 const pending=ctx.getPreciseCustomerLocation();
 timers[5000]();
 const coords={latitude:29.85,longitude:31.27,accuracy:20};
 success({coords,timestamp:Date.now()-60000});
 assert.equal(cleared,undefined);
 success({coords,timestamp:Date.now()});
 assert.equal((await pending).coords,coords);
 assert.equal(cleared,9);
 bridge.onmessage({data:'{"error":"timeout"}'});
});
test('driver reports a location even if accuracy is worse than 25 metres and renders the profile',async()=>{
 const html=fs.readFileSync('index.html','utf8');
 let send,body,bike;
 const map={getContainer:()=>({id:'driver-map'}),_driverOverlay:{clearLayers(){}}};
 const ctx=vm.createContext({state:{user:{id:1},orders:[],driver_profile:{}},tab:'driver',
   mapViews:[map],driverGuidanceDialog:null,requestDriverRoadRoute(){},showMapPoints(){},
   moveDriverBike(m,pos){bike=pos},document:{visibilityState:'visible'},$:()=>null,
   navigator:{geolocation:{watchPosition(cb){send=cb;return 2}}},
   api:async(name,payload)=>{assert.equal(name,'location');body=payload}});
 vm.runInContext(html.slice(html.indexOf('let locationWatch='),html.indexOf('let backgroundTrackingToken=')),ctx);
 vm.runInContext(maps.slice(maps.indexOf('function updateDriverMap'),maps.indexOf('async function initMaps')),ctx);
 ctx.startLocation();
 await send({coords:{latitude:29.85,longitude:31.27,accuracy:65},timestamp:Date.now()});
 assert.equal(body.accuracy_m,65);
 ctx.state.driver_profile={lat:body.lat,lon:body.lon};
 ctx.updateDriverMap();
 assert.deepEqual([...bike],[29.85,31.27]);
});
test('driver can retry offline even if cache storage fails',async()=>{
 const handlers={};
 const ctx=vm.createContext({URL,Response,Request,AbortController,setTimeout,clearTimeout,
 self:{location:new URL('https://walla3ha.com'),addEventListener:(n,f)=>handlers[n]=f},
 caches:{open:async()=>{throw Error('cache')}},fetch:async()=>{throw Error('network')}});
 vm.runInContext(fs.readFileSync('sw.js','utf8'),ctx);
 let page;
 handlers.fetch({request:{method:'GET',mode:'navigate',url:'https://walla3ha.com/driver?app_version=1.1.21'},respondWith:p=>page=p,waitUntil(){}});
 assert.match(await (await page).text(),/إعادة المحاولة/);
});
