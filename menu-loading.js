// Shared by the customer, merchant, driver and dashboard documents.
(()=>{
  const selector='.product-picture img,.product-media img,.merchant-art img,.basket-product img,.driver-product-item img,.admin-product-head img,img.order-item-photo,img.offer-artwork,.offer-entry img,.store-heading img';
  const tracked=new Map(), jobs=new Set();
  const chip=document.createElement('div');
  chip.hidden=true;
  chip.setAttribute('role','status');
  chip.setAttribute('aria-live','polite');
  chip.id='menu-loading';
  const style=document.createElement('style');
  style.textContent=`
    #menu-loading:not([hidden]){position:fixed;inset:auto;top:50%;left:50%;transform:translate(-50%,-50%);
      z-index:9900;pointer-events:none;display:flex;align-items:center;gap:10px;white-space:nowrap;
      font:600 14px/1.5 system-ui;color:#402715;background:#fff;border:1px solid #ffdbbf;
      box-shadow:0 5px 22px #53270026;border-radius:28px;padding:12px 18px;direction:rtl}
    #menu-loading::before{content:'';width:20px;height:20px;border:3px solid #ffddc2;
      border-top-color:#ef6500;border-radius:50%;animation:menu-progress .85s linear infinite}
    @keyframes menu-progress{to{transform:rotate(360deg)}}
    @media(prefers-reduced-motion:reduce){#menu-loading::before{animation:none}}
    img.menu-photo-failed{opacity:0}
  `;
  document.head.append(style);
  document.body.append(chip);
  let reveal,cap,quiet=false;
  function paint(){
    const busy=document.visibilityState!=='hidden'&&(jobs.size||Array.from(tracked.values()).some(r=>r.visible&&!r.done&&r.tries<3));
    if(!busy){
      clearTimeout(reveal);clearTimeout(cap);reveal=cap=null;quiet=false;chip.hidden=true;return;
    }
    const label=jobs.values().next().value?.label||'جارٍ تحميل الصور…';
    if(chip.textContent!==label)chip.textContent=label;
    if(quiet||reveal||!chip.hidden)return;
    reveal=setTimeout(()=>{
      reveal=null;chip.hidden=false;
      // A single unreachable image must not cover the menu indefinitely.
      cap=setTimeout(()=>{quiet=true;chip.hidden=true},9000);
    },650);
  }
  window.menuLoading=label=>{
    const job={label};jobs.add(job);paint();
    return ()=>{jobs.delete(job);paint()};
  };
  function finish(img,r){
    clearTimeout(r.timer);r.done=true;
    img.classList.remove('menu-photo-failed');
    paint();
  }
  function schedule(img,r,failed=false){
    clearTimeout(r.timer);
    if(!r.visible||r.done||document.visibilityState==='hidden'||r.tries>=5)return;
    if(failed)img.classList.add('menu-photo-failed');
    const delay=r.tries>=3?30000:failed?[900,2300,5000][r.tries]:14000;
    r.timer=setTimeout(()=>retry(img,r),delay);
  }
  function retry(img,r){
    if(!img.isConnected||tracked.get(img)!==r||!r.visible||r.done||document.visibilityState==='hidden')return;
    if(img.complete&&img.naturalWidth)return finish(img,r);
    r.tries++;
    img.loading='eager';
    // Keep signed URLs intact and only restart reads for visible images.
    img.removeAttribute('src');
    img.setAttribute('src',r.src);
    schedule(img,r);
    paint();
  }
  function visibility(img,visible){
    const r=tracked.get(img);
    if(!r||r.visible===visible)return;
    r.visible=visible;
    if(img.complete&&img.naturalWidth)finish(img,r);
    else schedule(img,r,img.complete);
    paint();
  }
  const observer=window.IntersectionObserver?new IntersectionObserver(entries=>{
    for(const e of entries)visibility(e.target,e.isIntersecting);
  }):null;
  function forget(img){
    const r=tracked.get(img);
    if(!r)return;
    clearTimeout(r.timer);observer?.unobserve(img);tracked.delete(img);
  }
  function watch(img){
    const src=img.getAttribute('src');
    if(tracked.get(img)?.src===src)return;
    forget(img);
    img.classList.remove('menu-photo-failed');
    if(!src||/^(data:|blob:)/i.test(src)||!img.isConnected)return;
    tracked.set(img,{src,visible:false,tries:0,done:false});
    if(observer)observer.observe(img);else visibility(img,true);
  }
  function scan(node){
    if(node.nodeType!==1)return;
    if(node.matches(selector))watch(node);
    node.querySelectorAll(selector).forEach(watch);
  }
  new MutationObserver(records=>{
    let removed=false;
    for(const m of records){
      if(m.type==='attributes'){
        if(m.target.matches(selector))watch(m.target);
      }else{
        if(m.removedNodes.length)removed=true;
        m.addedNodes.forEach(scan);
      }
    }
    if(removed)for(const img of tracked.keys())if(!img.isConnected)forget(img);
    paint();
  }).observe(document.body,{subtree:true,childList:true,attributes:true,attributeFilter:['src']});
  for(const event of ['load','error'])document.addEventListener(event,e=>{
    const img=e.target,r=tracked.get(img);
    if(!r||img.getAttribute('src')!==r.src)return;
    if(event==='load'&&img.naturalWidth)finish(img,r);
    else if(event==='error'&&!r.done)schedule(img,r,true);
  },true);
  function resume(event){
    for(const [img,r] of tracked){
      clearTimeout(r.timer);
      if(!r.visible||r.done||document.visibilityState==='hidden')continue;
      if(img.complete&&img.naturalWidth)finish(img,r);
      else if(event.type==='online'||img.complete||r.tries){r.tries=0;retry(img,r)}
      else schedule(img,r);
    }
    paint();
  }
  window.retryMenuPhotos=()=>resume({type:'online'});
  window.addEventListener('online',resume);
  document.addEventListener('visibilitychange',resume);
  scan(document.body);
})();
