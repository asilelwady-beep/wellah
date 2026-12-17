const assert = require('node:assert/strict');
const {test} = require('node:test');
const {readFileSync} = require('node:fs');
const {join} = require('node:path');
const {runInNewContext} = require('node:vm');

const html = readFileSync(join(__dirname,'../store.html'),'utf8');
const {stockLabel,prioritizeLowStock} = runInNewContext(
  html.slice(html.indexOf('function remainingStock('),html.indexOf('function renderProducts('))+
  '({stockLabel,prioritizeLowStock})',
  {number:new Intl.NumberFormat('ar-EG'),node:(tag,text)=>({text})}
);

test('show remaining units at the inclusive threshold and distinguish empty stock',()=>{
  assert.equal(stockLabel({stock:20}).text,'قرب يخلص · باقي ٢٠ قطعة');
  assert.equal(stockLabel({stock:19.75,sale_step_grams:10}).text,'قرب يخلص · باقي ١٩٫٧٥ كجم');
  assert.equal(stockLabel({stock:80,stock_kg:20,sold_by_weight:true}).text,'قرب يخلص · باقي ٢٠ كجم');
  assert.equal(stockLabel({stock:20.001,sold_by_weight:true}).className,'muted');
  assert.equal(stockLabel({stock:0}).text,'نفد المخزون');
});

test('prioritize across pages, preserving order and moving restocked items back',()=>{
  const items=Array.from({length:60},(_,id)=>({id,stock:40}));
  items[50].stock=20;
  items[59].stock=1;
  const ranked=prioritizeLowStock(items);
  assert.deepEqual(Array.from(ranked.slice(0,3),p=>p.id),[50,59,0]);
  assert.equal(new Set(ranked).size,60);
  items[50].stock=21;
  assert.equal(prioritizeLowStock(items)[0].id,59);
  assert.equal(stockLabel(items[50]).className,'muted');
});

test('round strip totals once, keeping complete boxes exact',()=>{
  const cents=runInNewContext(html.slice(html.indexOf('function stripCents('),html.indexOf('function previewStrip('))+'stripCents');
  assert.equal(cents(100,3),3333);
  assert.equal(cents(100,3,2),6667);
  assert.equal(cents(100,3,3),10000);
  assert.equal(cents(90,4),2250);
});
