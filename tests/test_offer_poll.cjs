const fs=require('node:fs'),vm=require('node:vm'),assert=require('node:assert/strict');
const html=fs.readFileSync(require('path').join(__dirname,'../store.html'),'utf8');
const snippet=html.slice(html.indexOf('let offerReadSequence='),html.indexOf('function showScreen('))+
 html.slice(html.indexOf('async function pollStoreProducts('),html.indexOf('async function syncStore('));
const pending=[];
let loads=0,paints=0;
const ctx={
 sessionVersion:1,sessionState:'signed-in',storeOffers:[],
 byId:id=>({hidden:id!=='offers-screen'}),
 request:()=>new Promise(resolve=>pending.push(resolve)),
 loadProducts:async conditional=>{assert(conditional);loads++},
 node:()=>({append(){}}),money:{format:String},
 offerList:{replaceChildren(){paints++}}
};
vm.runInNewContext(snippet,ctx);
(async()=>{
  await ctx.pollStoreProducts();
  assert.equal(loads,1);
  const newer=ctx.loadOffers();
  const offer={title:'promo',price:31};
  pending[1]({items:[offer]});
  await newer;
  pending[0]({items:[]});
  await new Promise(setImmediate);
  assert.equal(ctx.storeOffers[0].price,31);
  await ctx.pollStoreProducts();
  pending[2]({items:[offer]});
  await new Promise(setImmediate);
  assert.equal(paints,1);
  await ctx.pollStoreProducts();
  pending[3]({items:[]});
  await new Promise(setImmediate);
  assert.equal(ctx.storeOffers.length,0);
  assert.equal(paints,2);
  console.log('Store offer refresh, stale response and deletion passed');
})().catch(e=>{console.error(e);process.exitCode=1});
