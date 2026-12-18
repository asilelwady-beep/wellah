const assert=require('node:assert/strict'), fs=require('node:fs'),vm=require('node:vm');
const html=fs.readFileSync(require('path').join(__dirname,'../index.html'),'utf8');
const code=html.slice(html.indexOf('function quotedCheckoutCents()'),html.indexOf('function canCancel(o)'));
async function check(kind,oldFee,newFee,discount,shouldStop){
  let message='',proceeded=false;
  const context={
    kind,deliveryQuote:oldFee===null?null:{fee:oldFee},prescriptionOnly:false,
    checkoutDiscountBreakdown:()=>context.deliveryQuote?{grossCents:context.deliveryQuote.fee*100,discountCents:context.discount}:null,
    discount:0,kmPricing:()=>true,cartNeedsPrescription:()=>false,previewMode:false,
    submitting:false,checkingSubmission:false,recoverOrderSubmission:async()=>false,
    cartSubtotal:()=>0,window:{beginAppLoading:()=>()=>{}},unlockMessageAudio(){},
    resolveOrderLocation:async()=>{},chosenPoint:null,state:{settings:{}},cartPickupIds:()=>[1],
    calculateDeliveryQuote:async()=>{context.discount=discount;return context.deliveryQuote={fee:newFee,return_percent:50}},
    rememberCustomerAddress(){proceeded=true;throw Error('end of isolated test')},
    alert:m=>message=m
  };
  await vm.runInNewContext(code+';placeOrder()',context);
  assert.equal(proceeded,!shouldStop,message);
  if(shouldStop)assert.match(message,/راجع السعر/);
}
(async()=>{
  for(const kind of ['ride','delivery','products']){
    await check(kind,30,40,0,true);
    await check(kind,30,20,0,true);
    await check(kind,30,30,500,true);
    await check(kind,null,30,0,true);
    await check(kind,30,30,0,false);
  }
  console.log('15 quote review cases passed');
})().catch(e=>{console.error(e);process.exitCode=1});
