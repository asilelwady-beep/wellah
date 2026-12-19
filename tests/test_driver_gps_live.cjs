const fs=require('fs'),assert=require('node:assert/strict'),vm=require('vm');
const html=fs.readFileSync('index.html','utf8'),maps=fs.readFileSync('maps.js','utf8');
for(const m of html.matchAll(/<script[^>]*>([\s\S]*?)<\/script>/g))new Function(m[1]);
const state={user:{id:1},orders:[],driver_profile:{available:0},driver_shift:null,shift_required:true};
let ok,fail,retry,started=0,stopped=0,posts=[],icon;
const label={},map={getContainer:()=>({id:'driver-map'}),setView(){},distance:()=>5000};
const marker={addTo(){return this},bindPopup(){return this},setPopupContent(){},getLatLng(){return {}},setLatLng(){}};
const ctx=vm.createContext({window:{addEventListener(){},WallahaNative:{startDriverTracking(){started++},stopDriverTracking(){stopped++}}},
 document:{visibilityState:'visible',getElementById:()=>label},$:()=>label,tab:'driver',token:'test',state,selectedTripId:null,location:{origin:'https://example.test',pathname:'/driver'},
 navigator:{geolocation:{watchPosition(a,b){ok=a;fail=b;return 1},clearWatch(){}}},
 WallahaDriverGps:{postMessage(){this.onmessage({data:JSON.stringify({latitude:29.88,longitude:31.23,accuracy:10})})}},
 autoStartOrderSound(){},async api(path,data){assert.equal(path,'location');posts.push(data);return {ok:true}},
 setTimeout(fn,ms){if(ms!==30000)retry=fn;return 1},clearTimeout(){},map,
 L:{layerGroup:()=>({addTo(){return this},clearLayers(){}}),latLng:()=>({}),marker:()=>marker,divIcon(opt){icon=opt.html}}});
vm.runInContext(maps+'\nmapViews.push(map);requestDriverRoadRoute=()=>{};',ctx);
vm.runInContext(html.slice(html.indexOf('let locationWatch='),html.indexOf('async function autoStartOrderSound()')),ctx);
const fix=accuracy=>ok({coords:{latitude:29.881,longitude:31.231,accuracy},timestamp:Date.now()});
(async()=>{
 ctx.syncDriverAutomation();assert.equal(started,0);assert.equal(ok,undefined);
 state.driver_shift={id:9};state.shift_required=false;state.driver_profile.available=1;
 ctx.syncDriverAutomation();assert.equal(started,1);
 fail({code:1});assert.match(label.textContent,/أذونات/);
 ctx.retryDriverGps();await new Promise(setImmediate);
 assert.match(icon,/موتوسيكل الطيار/);assert.match(icon,/<svg/);assert.equal(posts.length,1);
 await fix(999);assert.equal(posts.length,1);await fix(9);assert.equal(posts.length,2);
 fail({code:3});const old=ok;retry();await new Promise(setImmediate);assert.notEqual(ok,old);
 assert.equal(posts.length,3);
 state.shift_required=true;ctx.syncDriverAutomation();await fix(3);
 assert.equal(stopped,1);assert.equal(posts.length,3);
 state.driver_shift=null;state.shift_required=false;ctx.syncDriverAutomation();assert.equal(ctx.hasLiveShift(),false);
 console.log('PASS shift gate, native tracking, permission recovery, SVG, GPS quality, timeout recovery, expired shift and late callbacks');
})().catch(e=>{console.error(e);process.exitCode=1});
