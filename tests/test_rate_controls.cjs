const fs=require('node:fs'),vm=require('node:vm'),assert=require('node:assert/strict');
const read=name=>fs.readFileSync(require('path').join(__dirname,'..',name),'utf8');
const html=read('index.html'),features=read('features.js');
const inputs={},sent=[];
const ctx={state:{settings:{}},money:String,esc:String,$:id=>inputs[id],
 api:async(path,data)=>sent.push({path,data}),alert:()=>{}};
const functions=html.split('\n').filter(l=>/^(const rideVehicles=|async function save(Km|Ride)Rate\()/.test(l)).join('\n');
vm.runInNewContext(functions+'\n'+features.slice(features.indexOf('function parcelRateCard('),features.indexOf('function ownerTripAlerts('))+';this.vehicles=rideVehicles;',ctx);
const cards=ctx.adminSectionHTML('admin-delivery-rate')+ctx.adminSectionHTML('admin-ride-rates');
for(const [,id] of cards.matchAll(/<input[^>]* id="([^"]+)"/g))inputs[id]={value:'3'};
(async()=>{
  assert.equal(ctx.vehicles.length,6);
  for(const [i,v] of ctx.vehicles.entries()){
    inputs['ride-base-'+v.key].value=String(30+i);
    await ctx.saveRideRate(v.key);
    assert.equal(sent[i].path,'ride-rates');
    assert.equal(sent[i].data.vehicle,v.value);
    assert.equal(sent[i].data.base,String(30+i));
  }
  inputs['s-km-base-fee'].value='41';inputs['parcel-fee'].value='52';
  await ctx.saveKmRate();await ctx.saveParcelRate();
  assert.equal(sent[6].path,'delivery-rate');assert.equal(sent[6].data.base_fee,'41');
  assert.equal(sent[7].path,'parcel-rate');assert.equal(sent[7].data.base_fee,'52');
  console.log('Six vehicle controls, parcel and shop controls passed');
})().catch(e=>{console.error(e);process.exitCode=1});
