const assert=require('node:assert/strict'),fs=require('node:fs'),vm=require('node:vm');
const html=fs.readFileSync('index.html','utf8');
const calls=[];
const ctx=vm.createContext({
  window:{},location:{pathname:'/other'},expectedAppRole:'customer',token:'example',
  clearStartupRetry(){},setTimeout,clearTimeout,AbortController,TextDecoder,Response,
  async recoverOrderSubmission(){calls.push('recover')},
  fetch(url,opts){
    assert.equal(opts.headers['X-Customer-Media'],'lazy');
    assert.equal(opts.headers.Authorization,'Bearer example');
    calls.push(url);
    if(calls.length===1)return new Promise(()=>opts.signal.addEventListener('abort',()=>calls.push('abort')));
    return Promise.resolve(new Response('{"orders":[{"id":7}]}'));
  }
});
function include(start,end){
  const i=html.indexOf(start);
  vm.runInContext(html.slice(i,html.indexOf(end,i)),ctx);
}
include('const customerReads=', '</script>');
include('async function retryStateRead(', 'window.appFetchWithTimeout=');
include('async function retryAppData(', 'const adminCatalogFields=');
ctx.performRefresh=async()=>{
  try{
    const {data}=await ctx.fetchCustomerData('/api/state?customer_catalog=compact',{headers:{Authorization:'Bearer example'}});
    ctx.state=data;
  }catch(e){assert.equal(e.name,'SupersededRead')}
};
(async()=>{
  const button={};
  const first=ctx.refresh(true);
  const second=ctx.retryAppData(button);
  assert.equal(button.disabled,true);
  assert.equal(calls[1],'abort');
  await Promise.all([first,second]);
  assert.equal(button.disabled,false);
  assert.equal(ctx.state.orders[0].id,7);
  assert.deepEqual(calls,[calls[0],'abort',calls[0],'recover']);
  assert.equal(vm.runInContext('customerReads.size',ctx),0);
  console.log('Retry interrupts a stalled read and recovers an existing order.');
})().catch(e=>{console.error(e);process.exitCode=1});
