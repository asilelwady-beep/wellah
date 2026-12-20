const fs=require('fs'),vm=require('vm'),assert=require('node:assert/strict');
const src=fs.readFileSync('features.js','utf8');
const context=vm.createContext({state:{shift_required:true},esc:String,driverPageTitle:(_,title)=>title,driverIcon:()=>'',document:{getElementById:()=>null},$:()=>({}),refresh:async()=>{},featureAPI:async(path,payload)=>{context.sent={path,payload}}});
vm.runInContext(src.slice(src.indexOf('let shiftCameraStream'),src.indexOf('let shiftReviewArchive')),context);
(async()=>{
  context.openShiftCamera=()=>{};
  for(const hours of [8,12]){
    assert.ok(context.driverShiftPanel(true).includes('startShiftCamera('+hours+')'));
    context.startShiftCamera(hours);
    await vm.runInContext("shiftPhoto='photo';saveDriverShift()",context);
    assert.equal(context.sent.path,'driver/shift/start');
    assert.equal(context.sent.payload.duration_hours,hours);
  }
  context.state.next_shift_at='2026-12-21T06:00:00+00:00';
  const locked=context.driverShiftPanel(true);
  assert.match(locked,/انتهى الشيفت/);
  assert.doesNotMatch(locked,/startShiftCamera/);
  context.state.shift_required=false;
  context.state.driver_shift={id:1,started_at:'2026-12-20T06:00:00Z',duration_hours:8,ends_at:'2026-12-20T14:00:00Z'};
  assert.match(context.driverShiftPanel(),/٨ ساعات/);
  context.window={appConfirm:async()=>true};
  for(const hours of [4,2]){
    context.state.shift_extension={hours,shift_id:1,ends_at:'2026-12-20T18:00:00Z',rest_hours:hours===4?6:8};
    for(const locked of [false,true]){
      context.state.shift_required=locked;
      assert.match(context.driverShiftPanel(),/extendDriverShift\(1\)/);
    }
    await context.extendDriverShift(1);
    assert.equal(context.sent.path,'driver/shift/extend');
    assert.equal(context.sent.payload.hours,hours);
  }
  console.log('PASS shift selection, API payload, active and locked screens');
})().catch(e=>{console.error(e);process.exitCode=1});
