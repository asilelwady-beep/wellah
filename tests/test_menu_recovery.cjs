const fs=require('node:fs'),vm=require('node:vm'),assert=require('node:assert/strict');
let now=0,id=0,chip,intersect,mutate;
const timers=new Map(),listeners={};
function later(fn,ms){timers.set(++id,{fn,when:now+ms});return id}
function advance(ms){
  const end=now+ms;
  for(;;){
    const item=[...timers].sort((a,b)=>a[1].when-b[1].when)[0];
    if(!item||item[1].when>end)break;
    now=item[1].when;timers.delete(item[0]);item[1].fn();
  }
  now=end;
}
function image(src){
  return {nodeType:1,isConnected:true,complete:false,naturalWidth:0,attempts:0,
    classList:{add(){},remove(){}},matches:()=>true,querySelectorAll:()=>[],
    getAttribute:()=>src,removeAttribute(){},setAttribute(k,v){assert.equal(v,src);this.attempts++}};
}
const a=image('/photo.jpg'),b=image('/other.jpg'),c=image('/bad.jpg');
const doc={visibilityState:'visible',head:{append(){}},body:{nodeType:1,matches:()=>false,
  querySelectorAll:()=>[a,b,c],append(n){chip=n}},createElement:()=>({setAttribute(){}}),
  addEventListener:(name,fn)=>listeners[name]=fn};
const ctx={document:doc,addEventListener:doc.addEventListener,setTimeout:later,clearTimeout:i=>timers.delete(i),
  IntersectionObserver:class{constructor(f){intersect=f}observe(){}unobserve(){}},
  MutationObserver:class{constructor(f){mutate=f}observe(){}}};
ctx.window=ctx;
vm.runInNewContext(fs.readFileSync('menu-loading.js','utf8'),ctx);
const visible=(target,isIntersecting=true)=>intersect([{target,isIntersecting}]);
visible(a);advance(500);assert(chip.hidden);advance(200);assert(!chip.hidden);
a.complete=true;listeners.error({target:a});advance(950);
assert.equal(a.attempts,1);assert.equal(b.attempts,0);
a.naturalWidth=100;listeners.load({target:a});assert(chip.hidden);
visible(b);advance(800);listeners.online({type:'online'});assert.equal(b.attempts,1);
assert.equal(a.attempts,1);visible(b,false);assert(chip.hidden);
visible(c);advance(700);assert(!chip.hidden);
advance(9400);assert(chip.hidden);advance(5000);assert.equal(c.attempts,1);
c.isConnected=false;mutate([{type:'childList',removedNodes:[c],addedNodes:[]}]);
advance(60000);assert.equal(c.attempts,1);
const done=ctx.menuLoading('تحميل المنتجات');advance(700);assert(!chip.hidden);done();assert(chip.hidden);
const html=fs.readFileSync('index.html','utf8');
const code=html.slice(html.indexOf('function clearSyncWarning()'),html.indexOf('async function fetchCustomerData('))+
 html.slice(html.indexOf('function pollCustomerLive()'),html.indexOf('function syncCustomerOnOpen()'));
const sync={window:{},state:{customer_live_revision:5},token:'test',previewMode:false,connectionMessage:'retry',
  startupRetryTimer:1,customerLiveTimer:null,customerLiveInFlight:null,expectedAppRole:'customer',cachedReadOnly:false,cachedCatalogActive:false,
  submitting:false,refreshInFlight:null,clearTimeout(){},setTimeout(){},checkAppUpdate(){},
  document:{visibilityState:'visible',querySelector:s=>s.startsWith('#app')?{remove(){sync.removed=true}}:null},
  fetchJsonWithTimeout:async()=>({response:{ok:true},data:{customer_live_revision:5,changed:false}})};
vm.runInNewContext(code,sync);
(async()=>{
  await sync.pollCustomerLive();
  assert.equal(sync.connectionMessage,'');assert(sync.removed);
  sync.cachedReadOnly=true;sync.connectionMessage='cached';
  await sync.pollCustomerLive();assert.equal(sync.connectionMessage,'cached');
  console.log('Delayed loader, visible image retries, reconnect, slow/broken images, cleanup and unchanged sync passed');
})().catch(e=>{console.error(e);process.exitCode=1});
const store=fs.readFileSync('store.html','utf8');
const storeCode=store.slice(store.indexOf('const productPageSize='),store.indexOf('let offerOptionProducts;'));
const fields={'products-screen':{hidden:false},'product-status':{textContent:''}};
let fail=true,active=0;
const shop={byId:id=>fields[id],sessionVersion:1,sessionState:'signed-in',
 window:{menuLoading(){active++;return ()=>active--}},
 request:async()=>{if(fail)throw Error('offline');return {unchanged:true}}};
vm.runInNewContext(storeCode,shop);
(async()=>{
  await assert.rejects(shop.loadProducts(true));assert.equal(active,0);
  assert.match(fields['product-status'].textContent,/تعذر/);
  fail=false;await shop.loadProducts(true);assert.equal(fields['product-status'].textContent,'');
  fail=true;await assert.rejects(shop.loadProducts(true));
  fields['product-status'].textContent='تم الحفظ';fail=false;await shop.loadProducts(true);
  assert.equal(fields['product-status'].textContent,'تم الحفظ');
  assert.equal(active,0);console.log('Store recovery and unrelated save message passed');
})().catch(e=>{console.error(e);process.exitCode=1});
