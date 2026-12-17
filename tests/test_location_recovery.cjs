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
test('driver map gets the fresh fix before upload',()=>{
 let count=0;
 const ctx=vm.createContext({updateDriverMap(){count++}});
 vm.runInContext(maps.slice(maps.indexOf('function validMapPoint'),maps.indexOf('function parseMapCoordinates'))+
 maps.slice(maps.indexOf('let localDriverFix'),maps.indexOf('function updateDriverMap')),ctx);
 const coords={latitude:29.85,longitude:31.27,accuracy:12};
 ctx.displayDriverFix({coords,timestamp:Date.now()-70000},1);
 assert.equal(count,0);
 ctx.displayDriverFix({coords,timestamp:Date.now()},1);
 assert.equal(count,1);
 const now=Date.now();
 const push=(accuracy,age,lat=29.85)=>ctx.displayDriverFix({coords:{...coords,accuracy,latitude:lat},timestamp:now-age},2);
 assert.equal(push(100,1000),false);
 assert.equal(push(12,11000),false);
 assert.equal(push(25,4000),true);
 assert.equal(push(9,5000),false);
 assert.equal(push(8,3000,29.90),false);
 assert.equal(push(10,2000,29.90001),true);
 assert.equal(count,3);
});
test('weak driver signal shows an area, then a precise fix replaces it',()=>{
 const map={getContainer:()=>({id:'driver-map'}),_driverOverlay:{clearLayers(){}},
   fitBounds(){this.focused=true},removeLayer(){this.removed=true}};
 const ctx=vm.createContext({state:{user:{id:1},orders:[]},mapViews:[map],tab:'driver',
   driverGuidanceDialog:null,requestDriverRoadRoute(m,pos){m.origin=pos},showMapPoints(){},
   moveDriverBike(m,pos){m.bike=pos},L:{circle:(coords,options)=>({addTo(){return this},getBounds(){return coords},radius:options.radius})}});
 vm.runInContext(maps.slice(maps.indexOf('function validMapPoint'),maps.indexOf('function parseMapCoordinates'))+
   maps.slice(maps.indexOf('let localDriverFix'),maps.indexOf('async function initMaps')),ctx);
 const fix=(accuracy,age=0)=>({coords:{latitude:29.85,longitude:31.27,accuracy},timestamp:Date.now()-age});
 assert.equal(ctx.previewDriverArea(fix(1700,31000),1),false);
 assert.equal(ctx.previewDriverArea(fix(1700),1),true);
 assert.equal(map._driverArea.radius,1700);
 assert.equal(map.focused,true);
 assert.equal(map.origin,null);
 assert.equal(ctx.displayDriverFix(fix(12),1),true);
 assert.equal(map._driverArea,null);
 assert.equal(map.bike[0],29.85);
 assert.equal(ctx.previewDriverArea(fix(95),1),false);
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
