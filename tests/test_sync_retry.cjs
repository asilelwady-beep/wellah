const vm=require('node:vm'),fs=require('node:fs'),test=require('node:test'),assert=require('node:assert/strict');
const html=fs.readFileSync('index.html','utf8');
for(const script of html.matchAll(/<script(?: [^>]*)?>([\s\S]*?)<\/script>/g))new vm.Script(script[1]);
const ctx=vm.createContext({setTimeout:f=>f(),navigator:{onLine:false}});
vm.runInContext(html.slice(html.indexOf('async function retryStateRead'),html.indexOf('async function fetchCustomerData')),ctx);
test('retry a failed read even when Android reports offline',async()=>{
 let attempts=0;
 const result=await ctx.retryStateRead(async()=>{
   if(!attempts++)throw new TypeError('network changed');
   return {response:{status:200}};
 });
 assert.equal(attempts,2);
 assert.equal(result.response.status,200);
});
test('do not retry authentication failures or loop on server failures',async()=>{
 for(const status of [401,503]){
   let count=0;
   await ctx.retryStateRead(async()=>{count++;return {response:{status}}});
   assert.equal(count,status===401?1:2);
 }
});
test('success clears the warning without rebuilding the page',()=>{
 let removed=false;
 ctx.document={querySelector:()=>({remove(){removed=true}})};
 ctx.offline=true;ctx.connectionMessage='stale';
 ctx.clearSyncWarning();
 assert.ok(removed);assert.equal(ctx.connectionMessage,'');assert.equal(ctx.offline,false);
});
