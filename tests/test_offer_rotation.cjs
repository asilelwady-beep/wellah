const assert=require('node:assert/strict'),fs=require('node:fs'),vm=require('node:vm');
const html=fs.readFileSync('index.html','utf8');
const from=html.indexOf('function bannerPurchaseProduct(');
const to=html.indexOf('function customerHome()',from);
assert.notEqual(from,-1);
let now=0,timer=null;
const ctx=vm.createContext({HTMLElement:class{dataset={};setAttribute(){} addEventListener(){} removeEventListener(){}},customElements:{define(name,cls){ctx.Carousel=cls}},
  Date:{now:()=>now},document:{hidden:false,addEventListener(){},removeEventListener(){}},
  setTimeout(fn,ms){timer={fn,ms};return 1},clearTimeout(){timer=null},esc:s=>String(s).replaceAll('<','&lt;')});
vm.runInContext(html.slice(html.indexOf('const merchantClock ='),html.indexOf('function merchantCards('))+html.slice(from,to),ctx);
function mount(list){
  ctx.state={banner_offers:list.map(title=>({title,detail:''}))};
  const markup=ctx.customerOffersMarkup();
  if(!list.length){assert.equal(markup,'');return}
  assert.ok(markup.includes('walla-offers'));
  const node=new ctx.Carousel(),slides=list.map(()=>({hidden:false,style:{setProperty(){}},setAttribute(){}}));
  node.querySelectorAll=()=>slides;
  node.querySelector=()=>null;
  node.connectedCallback();
  return {node,at:()=>slides.findIndex(s=>!s.hidden)};
}
mount([]);
const one=mount(['عرض']);assert.equal(one.at(),0);assert.equal(timer,null);one.node.disconnectedCallback();
const titles=['أ','ب','ج','د'];
let c=mount(titles);assert.equal(c.at(),0);
const advance=()=>{now+=timer.ms;timer.fn()};
advance();assert.equal(c.at(),1);
now+=800;c.node.disconnectedCallback();assert.equal(timer,null);c=mount(titles);
assert.equal(c.at(),1);assert.equal(timer.ms,1200);
advance();assert.equal(c.at(),2);advance();assert.equal(c.at(),3);advance();assert.equal(c.at(),0);
c.node.togglePause();assert.equal(timer,null);
c.node.nextSlide();assert.equal(c.at(),1);assert.equal(timer,null);
c.node.togglePause();assert.ok(timer);c.node.disconnectedCallback();
ctx.state={banner_offers:[{title:'<img>',detail:''}]};
assert.ok(ctx.customerOffersMarkup().includes('&lt;img>'));
ctx.state={banner_offers:[{title:'عرض تجريبي',detail:'٢٥ جنيه',image:'/banner-image/test.jpg'}]};
assert.match(ctx.customerOffersMarkup(),/<img class="offer-artwork" src="\/banner-image\/test.jpg"/);
assert.ok(ctx.customerOffersMarkup().includes('عرض تجريبي · ٢٥ جنيه'));
assert.match(ctx.customerOffersMarkup(),/<img class="offer-backdrop"[^>]*aria-hidden="true"/);
ctx.state={banner_offers:[{title:'عرض نصي',detail:'اليوم'}]};
assert.ok(!ctx.customerOffersMarkup().includes('offer-backdrop'));
console.log('Passed empty, single, four-offer rotation, wrap and refresh without reset.');
ctx.state={banner_offers:[{title:'عرض المتجر',detail:'تفاصيل',purchase:{merchant_id:4,merchant_name:'مخزن ولعه',merchant_category:'سوبر ماركت',store_available:true,available:false}}]};
const linked=ctx.customerOffersMarkup();
assert.match(linked,/من مخزن ولعه/);
assert.match(linked,/openOfferMerchant\(0\)/);
assert.ok(!linked.includes('disabled'),'A store-only offer has one working store action, not a dead purchase button');
const features=fs.readFileSync('features.js','utf8');
const savedState={banner_editor:{revision:0,offers:[]},user:{role:'admin'}};
let sent,confirmDeletion=false;
const editor=vm.createContext({
  state:savedState,adminPage:'admin-banner-offers',esc:ctx.esc,
  document:{querySelector:()=>null},window:{appNotify(){},async appConfirm(){return confirmDeletion}},render(){editor.adminBannerOffers()},
  async featureAPI(path,payload){
    assert.equal(path,'admin/banner-offers');
    sent=JSON.parse(JSON.stringify(payload));
    const previous=savedState.banner_editor;
    const offers=sent.action==='remove'?previous.offers.filter((_,index)=>index!==sent.index):sent.offers;
    return {revision:previous.revision+1,offers};
  }
});
vm.runInContext(features.slice(features.indexOf('let bannerDraft='),features.indexOf('function adminNeedsProducts')),editor);
(async()=>{
  assert.match(editor.adminBannerOffers(),/إضافة عرض/);
  for(const title of ['أ','ب','ج','د']){editor.addBannerOffer();editor.editBannerOffer(['أ','ب','ج','د'].indexOf(title),'title',title)}
  editor.moveBannerOffer(3,-1);
  editor.editBannerOffer(1,'visible',false);
  editor.removeBannerOffer(0);
  assert.match(editor.adminBannerOffers(),/value="د"/);
  await editor.publishOffers({preventDefault(){}});
  assert.deepEqual(sent.offers.map(o=>o.title),['ب','د','ج']);assert.equal(sent.offers[0].visible,false);
  assert.equal(savedState.banner_editor.revision,1);
  editor.editBannerOffer(2,'title','تعديل قيد الحفظ');
  editor.moveBannerOffer(1,-1);
  sent=null;
  await editor.removeBannerOffer(0);
  assert.equal(sent,null);
  confirmDeletion=true;
  await editor.removeBannerOffer(0);
  assert.deepEqual(sent,{action:'remove',revision:1,index:1});
  assert.deepEqual(savedState.banner_editor.offers.map(o=>o.title),['ب','ج']);
  assert.match(editor.adminBannerOffers(),/تعديل قيد الحفظ/);
  await editor.publishOffers({preventDefault(){}});
  assert.equal(sent.revision,2);
  assert.deepEqual(sent.offers.map(o=>o.title),['ب','تعديل قيد الحفظ']);
  console.log('Passed owner add, edit, reorder, hide, remove and publish.');
})().catch(e=>{console.error(e);process.exitCode=1});

ctx.state={banner_offers:[
  {title:'Other store',purchase:{merchant_id:7}},
  {title:'First local',purchase:{merchant_id:4,available:true,product_id:21}},
  {title:'Unlinked'},
  {title:'Second local',purchase:{merchant_id:4,available:true,product_id:22}}
]};
ctx.searchableProducts=()=>[
  {id:21,merchant_id:4,active:true,stock:2,price:20,original_price:25,discount_percent:20},
  {id:22,merchant_id:4,active:true,stock:2}
];
ctx.hasCatalogPrice=()=>true;
ctx.money=n=>String(n);
ctx.productPrice=()=>20;
ctx.soldByWeight=()=>false;
vm.runInContext(html.slice(html.indexOf('function customerProductPrice('),html.indexOf('function weightLabel(')),ctx);
const discounted=ctx.customerProductPrice(ctx.searchableProducts()[0]);
assert.match(discounted,/<del[^>]*>25<\/del>/);
assert.match(discounted,/>20<\/span>/);
assert.match(discounted,/خصم ٢٠٪/);
assert.equal(ctx.customerProductPrice(ctx.searchableProducts()[1]),'20');
const home=ctx.customerOffersMarkup();
assert.match(home,/Other store/);
assert.match(home,/Unlinked/);
const store=ctx.customerOffersMarkup(4);
assert.match(store,/First local/);
assert.match(store,/Second local/);
assert.doesNotMatch(store,/Other store|Unlinked/);
assert.match(store,/openOfferCard\(1\)/);
assert.match(store,/openOfferCard\(3\)/);
assert.match(store,/data-offer-next/);
assert.doesNotMatch(ctx.customerOffersMarkup(7),/data-offer-next/);
assert.equal(ctx.customerOffersMarkup(99),'');
const storeStart=html.indexOf('function customerStore()');
assert.match(html.slice(storeStart,html.indexOf('\n',storeStart)), /customerOffersMarkup\(m\.id\)/);
