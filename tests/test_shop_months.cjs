const assert=require('node:assert/strict'),fs=require('node:fs');
const src=fs.readFileSync('features.js','utf8');
const state={merchants:[{id:1,name:'النور'},{id:2,name:'الخير'},{id:3,name:'الشمس'}],
 orders:['delivered','returned','cancelled','picked_up','delivered'].map((status,id)=>({
 id,status,created_at:id===4?'2026-11-30T21:59:59Z':'2026-11-30T22:00:00Z',
 shop_cents:id===4?{1:9000}:{1:2000,2:1100}
 }))};
const esc=String,displayOrderNumber=o=>o.id,orderStatusLabel=o=>o.status;
eval(src.slice(src.indexOf("let shopMonth="),src.indexOf("function adminDailyLedger"))+
 src.split('\n').filter(l=>/^function (normalizeAdminOrderSearch|adminOrderDateText)\(/.test(l)).join('\n')+
 src.slice(src.indexOf('function adminCancelReason('),src.indexOf('function adminOrderSummary('))+`
 const report=m=>shopReport(state.merchants,state.orders,m);
 assert.deepEqual(report('2026-12').map(s=>s.sales),[2000,1100,0]);
 assert.deepEqual(report('2026-12')[0].counts,{delivered:1,returned:1,cancelled:1,active:1});
 assert.equal(report('2026-11')[0].sales,9000);
 assert.equal(report('2027-01')[0].entries.length,0);
 shopMonth='2026-12';
 assert.equal(adminShopLedger().split('كشف الطلبات').length,4);
 shopChoice=1;shopFilter='cancelled';
 assert.match(adminShopLedger(),/طلب #2/);
 assert.doesNotMatch(adminShopLedger(),/طلب #1/);
`);
