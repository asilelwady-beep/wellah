const tripRouteCache=new Map();
function tripRouteTarget(o){if(o.status==='returning')return {lat:o.pickup_lat,lon:o.pickup_lon,label:o.kind==='products'?'مكان المحل':'مكان المرسل'};return ['assigned','ready'].includes(o.status)?(o.shop_anywhere?null:{lat:o.pickup_lat,lon:o.pickup_lon,label:'مكان الاستلام'}):['picked_up','on_way'].includes(o.status)?{lat:o.latitude,lon:o.longitude,label:'عنوان العميل'}:null}
function drawTripRoute(map,o){
 const info=document.getElementById('trip-route-info'),target=tripRouteTarget(o);
 if(info)info.textContent=target?'اضغط الاتجاهات إلى '+target.label+' لفتح الملاحة من موقعك الحالي.':o.shop_anywhere&&['assigned','ready'].includes(o.status)?'اختار سوبر ماركت قريب، راجع صور المنتجات، ثم أكد شراءها.':'تابع حالة الطلب على الخريطة.';
}

/* Map UI for the three signed-in roles. Coordinates are stored only with orders. */
let mapViews=[];
let chosenPoint=null;
let chosenPickup=null;
let mapPinMode='destination';
let merchantPoint=null;
let merchantEditorDraft=null;
let merchantMapView=null;
let trackingOrderId=null;
const mapCenter=[29.8513,31.2744];
window.pickCurrentLocation=()=>alert('الخريطة لم تُحمّل بعد. تحقق من الاتصال ثم حدّث الصفحة.');
window.selectMapPinMode=()=>alert('الخريطة لم تُحمّل بعد. تحقق من الاتصال ثم حدّث الصفحة.');

function isMapMounted(map){return !!map&&mapViews.includes(map)&&map.getContainer().isConnected&&!!map._mapPane}
function closeExpandedMap(){
  const el=document.querySelector('.map.map-expanded');
  if(!el)return;
  if(el._searchPanel){
    const {panel,form,results}=el._searchPanel;
    el.before(form);
    el.after(results);
    panel.remove();
    el._searchPanel=null;
  }
  el.classList.remove('map-expanded');
  document.body.classList.remove('map-open');
  const map=mapViews.find(m=>m.getContainer()===el);
  if(map)requestAnimationFrame(()=>{if(isMapMounted(map))map.invalidateSize()});
}
window.addEventListener('keydown',e=>{if(e.key==='Escape')closeExpandedMap()});
function expandMap(map){
  closeExpandedMap();
  const el=map.getContainer();
  el.classList.add('map-expanded');
  document.body.classList.add('map-open');
  if(el.id==='customer-map'||el.id==='pickup-map'){
    const pickup=el.id==='pickup-map';
    const form=document.querySelector(pickup?'.map-search:has(#pickup-map-search)':'.map-search:has(#map-search)');
    const results=document.getElementById(pickup?'pickup-map-search-results':'map-search-results');
    if(form&&results){
      const panel=document.createElement('section');
      panel.className='map-search-panel';
      panel.setAttribute('aria-label',pickup?'بحث وتحديد نقطة الاستلام':'بحث وتحديد نقطة الوصول');
      const title=document.createElement('h3');
      title.textContent=pickup?(kind==='delivery'?'حدد مكان المرسل':'حدد نقطة الاستلام'):(kind==='delivery'?'حدد مكان المستلم':'حدد نقطة الوصول');
      const hint=document.createElement('p');
      hint.textContent='ابحث بالاسم، اختر النتيجة، ثم راجع الدبوس على الخريطة.';
      const done=document.createElement('button');
      done.type='button';
      done.className='map-panel-done';
      done.textContent='تأكيد الدبوس والعودة';
      done.addEventListener('click',closeExpandedMap);
      panel.append(title,hint,form,results,done);
      L.DomEvent.disableClickPropagation(panel);
      L.DomEvent.disableScrollPropagation(panel);
      el.append(panel);
      el._searchPanel={panel,form,results};
    }
  }
  const refresh=()=>{if(isMapMounted(map))map.invalidateSize({pan:false})};
  requestAnimationFrame(refresh);
  setTimeout(refresh,250);
  setTimeout(refresh,650);
}
function validMapPoint(lat,lon){
  lat=Number(lat);lon=Number(lon);
  return Number.isFinite(lat)&&Number.isFinite(lon)&&lat>=-90&&lat<=90&&lon>=-180&&lon<=180?{lat,lon}:null;
}
function parseMapCoordinates(raw){
  const text=String(raw||'').trim();
  const direct=text.match(/^(?:geo:)?\s*(-?\d{1,2}\.\d+)\s*[,،]\s*(-?\d{1,3}\.\d+)/i);
  if(direct)return validMapPoint(direct[1],direct[2]);
  const link=text.match(/https?:\/\/[^\s<>]+/i);
  if(!link)return null;
  let url;try{url=new URL(link[0])}catch{return null}
  const data=url.href.match(/!3d(-?\d{1,2}\.\d+)!4d(-?\d{1,3}\.\d+)/i);
  if(data)return validMapPoint(data[1],data[2]);
  for(const name of ['q','query','ll','daddr','destination']){
    const val=url.searchParams.get(name),match=val?.match(/(-?\d{1,2}\.\d+)\s*[,،]\s*(-?\d{1,3}\.\d+)/);
    if(match)return validMapPoint(match[1],match[2]);
  }
  const mlat=url.searchParams.get('mlat'),mlon=url.searchParams.get('mlon');
  if(mlat&&mlon)return validMapPoint(mlat,mlon);
  const at=url.href.match(/@(-?\d{1,2}\.\d+)\s*,\s*(-?\d{1,3}\.\d+)/);
  return at?validMapPoint(at[1],at[2]):null;
}
async function searchMapAddress(mode='destination'){
  const pickup=mode==='pickup';
  const input=document.getElementById(pickup?'pickup-map-search':'map-search'),results=document.getElementById(pickup?'pickup-map-search-results':'map-search-results');
  const setPoint=pickup?window.setCustomerPickupPoint:window.setCustomerMapPoint;
  if(!input||!results||!setPoint)return;
  const query=input.value.trim();
  results.replaceChildren();
  const status=document.createElement('p');results.appendChild(status);
  if(!query){status.textContent='اكتب اسم مكان أو شارع، أو الصق رابط لوكيشن';return}
  let point=parseMapCoordinates(query);
  if(point){setPoint(point.lat,point.lon,'المكان من رابط اللوكيشن');status.textContent='تم تحديد المكان من اللوكيشن. راجع العلامة على الخريطة.';return}
  let address=query;
  if(/^https?:\/\//i.test(query)){
    status.textContent='جارٍ قراءة رابط اللوكيشن…';
    try{
      const response=await (window.appFetchWithTimeout||fetch)('/api/resolve-map-link?url='+encodeURIComponent(query),{},10000);
      const data=await response.json();if(!response.ok)throw Error(data.error||'تعذر قراءة الرابط');
      point=parseMapCoordinates(data.url);
      if(!point)throw Error('الرابط لا يحتوي نقطة دقيقة؛ افتحه وانسخ رابط المكان أو حدد العلامة على الخريطة');
      setPoint(point.lat,point.lon,'المكان من رابط اللوكيشن');
      status.textContent='تم تحديد المكان من اللوكيشن. راجع العلامة على الخريطة.';
    }catch(error){status.textContent=error.message}
    return;
  }
  status.textContent='جارٍ البحث عن العنوان…';
  try{
    const response=await (window.appFetchWithTimeout||fetch)('/api/geocode?q='+encodeURIComponent(query),{},20000);
    const data=await response.json();if(!response.ok)throw Error(data.error||'تعذر البحث');
    const places=data.results||[];
    if(!places.length){status.textContent='لم أجد نتيجة مؤكدة. جرّب اسم المكان مع القرية، أو الصق رابط Google Maps.';return}
    status.textContent='اختار المكان الصحيح من النتائج:';
    for(const place of places.slice(0,5)){
      const button=document.createElement('button');
      button.type='button';
      button.className='map-place-result';
      const icon=document.createElement('span');icon.className='map-place-icon';icon.textContent='📍';
      const label=document.createElement('span');label.textContent=place.label||address;
      button.append(icon,label);
      button.addEventListener('click',()=>{
        setPoint(place.lat,place.lon,place.label||address);
        status.textContent='تم اختيار '+(place.label||address)+' — تأكد أن العلامة على مدخل المكان الصحيح قبل حساب السعر.';
        for(const item of results.querySelectorAll('button'))item.setAttribute('aria-pressed',String(item===button));
      });
      results.appendChild(button);
    }
  }catch(error){status.textContent=error.message||'تعذر البحث؛ حدد النقطة على الخريطة'}
}
window.searchCustomerMapAddress=()=>searchMapAddress('destination');
window.searchPickupMapAddress=()=>searchMapAddress('pickup');

let pendingAndroidCustomerGps;
function getAndroidCustomerGps(bridge) {
  if (pendingAndroidCustomerGps) return pendingAndroidCustomerGps;
  const messages = {
    permission: 'اسمح بالموقع الدقيق لولعه من إعدادات أندرويد، واضغط تحديد موقعي تاني.',
    disabled: 'شغّل خدمة الموقع في أندرويد واضغط تحديد موقعي تاني.',
    timeout: 'إشارة GPS ضعيفة. جرّب في مكان مفتوح واضغط تحديد موقعي تاني.'
  };
  const unavailable = 'تعذر التقاط موقع دقيق من GPS.';
  pendingAndroidCustomerGps = new Promise((resolve, reject) => {
    const timer = setTimeout(() => reject(new Error(unavailable)), 45000);
    bridge.onmessage = event => {
      try {
        const fix = JSON.parse(event.data);
        if (fix.error) throw Object.assign(new Error(messages[fix.error] || unavailable), {code: fix.error});
        if (!validMapPoint(fix.latitude, fix.longitude) ||
            !Number.isFinite(fix.accuracy) || fix.accuracy <= 0 || fix.accuracy > 15) {
          throw new Error(unavailable);
        }
        resolve({coords: fix, satelliteGps: true});
      } catch (error) {
        reject(error);
      } finally {
        clearTimeout(timer);
      }
    };
    try {
      bridge.postMessage('locate');
    } catch (error) {
      clearTimeout(timer);
      reject(error);
    }
  }).finally(() => {
    bridge.onmessage = null;
    pendingAndroidCustomerGps = null;
  });
  return pendingAndroidCustomerGps;
}

function getPreciseCustomerLocation() {
  const bridge = globalThis.WallahaCustomerGps;
  if (bridge) {
    if (getPreciseCustomerLocation.pending) return getPreciseCustomerLocation.pending;
    const native = getAndroidCustomerGps(bridge);
    if (!navigator.geolocation) return native;
    // Give satellite GPS a head start. A fresh fused fix can also work indoors.
    return getPreciseCustomerLocation.pending = new Promise((resolve, reject) => {
      let done = false, started = false, cancel = () => {};
      const finish = (err, fix) => {
        if (done) return;
        done = true;
        clearTimeout(delay);
        cancel();
        if (err) reject(err); else resolve(fix);
      };
      const fallback = () => {
        if (started || done) return;
        started = true;
        getBrowserLocation(stop => { cancel = stop; }).then(
          fix => finish(null, fix), err => {
            if (err.code === 1) finish(err);
            else native.catch(nativeError => finish(nativeError));
          });
      };
      const delay = setTimeout(fallback, 5000);
      native.then(fix => finish(null, fix), err => {
        if (err.code === 'permission' || err.code === 'disabled') finish(err);
        else fallback();
      });
    }).finally(() => { getPreciseCustomerLocation.pending = null; });
  }
  return getBrowserLocation();
}
function getBrowserLocation(onCancel) {
  const gps = navigator.geolocation;
  const unavailable = 'تعذر تحديد موقعك. فعّل الموقع الدقيق أو حدد مكانك على الخريطة.';
  if (!gps) return Promise.reject(new Error(unavailable));
  return new Promise((resolve, reject) => {
    let watch;
    let finished = false;
    const finish = (error, position) => {
      if (finished) return;
      finished = true;
      clearTimeout(timer);
      if (watch != null) gps.clearWatch(watch);
      if (error) reject(error instanceof Error ? error : new Error(error));
      else resolve(position);
    };
    const timer = setTimeout(() => finish(unavailable), 15000);
    onCancel?.(() => finish(unavailable));
    watch = gps.watchPosition(position => {
      const {latitude, longitude, accuracy} = position.coords;
      const age = Date.now() - position.timestamp;
      if (Number.isFinite(accuracy) && accuracy > 0 && accuracy <= 50 &&
          age >= 0 && age <= 10000 && validMapPoint(latitude, longitude)) {
        finish(null, position);
      }
    }, error => {
      if (error.code === 1) finish(Object.assign(new Error('اسمح بالموقع الدقيق من إعدادات التطبيق ثم حاول تاني.'), {code:1}));
    }, {enableHighAccuracy: true, maximumAge: 0});
    if (finished) gps.clearWatch(watch);
  });
}

function clearMaps(){closeExpandedMap();for(const map of mapViews){if(map._gpsWatch!=null)navigator.geolocation?.clearWatch(map._gpsWatch);map._driverRouteController?.abort();if(map._driverMoveFrame)cancelAnimationFrame(map._driverMoveFrame);map.remove()}mapViews=[]}
function driverGpsFeedback(text){
  const label=document.getElementById('gps-feedback');
  if(label)label.textContent=text;
}
let driverGpsBusy=false;
async function locateDriverNow(center=true){
  const generation=gpsGeneration;
  if(driverGpsBusy||tab!=='driver'||!state)return;
  const account=state.user.id;
  driverGpsBusy=true;
  driverGpsFeedback('جارٍ تحديد موقعك بدقة…');
  try{
    const bridge=globalThis.WallahaDriverGps;
    const fix=bridge?await new Promise((resolve,reject)=>{
      const timer=setTimeout(()=>reject(Error('تعذّر التقاط إشارة GPS. جرّب في مكان مفتوح.')),30000);
      bridge.onmessage=event=>{
        clearTimeout(timer);
        try{
          const data=JSON.parse(event.data);
          if(data.error)throw Error(data.error==='permission'?'فعّل الموقع الدقيق من أذونات تطبيق الطيار.':data.error==='disabled'?'شغّل الموقع في الموبايل.':'إشارة GPS ضعيفة. جرّب في مكان مفتوح.');
          resolve({coords:data,timestamp:Date.now()});
        }catch(e){reject(e)}
      };
      try{bridge.postMessage('locate')}catch(e){clearTimeout(timer);reject(e)}
    }).finally(()=>{bridge.onmessage=null}):await getBrowserLocation();
    if(generation!==gpsGeneration||tab!=='driver'||state?.user?.id!==account)return;
    const {latitude:lat,longitude:lon,accuracy}=fix.coords;
    if(!validMapPoint(lat,lon)||!(accuracy>0&&accuracy<=75))throw Error('إشارة الموقع غير دقيقة حاليًا.');
    const map=mapViews.find(m=>m.getContainer().id==='driver-map');
    if(canShareGps())displayDriverFix(fix);
    if(map&&center){clearTimeout(map._driverResume);map._driverResume=null;map._driverDragging=false;followDriver(map,[lat,lon],driverLocalFix?.motion?.course,true)}
    if(!canShareGps()){driverGpsFeedback('الموقع ظاهر عندك فقط. مشاركة الموقع متوقفة.');return}
    const saved=await api('location',{lat,lon,accuracy_m:accuracy,fix_ms:fix.timestamp,foreground:document.visibilityState==='visible'});
    if(generation!==gpsGeneration||tab!=='driver'||state?.user?.id!==account)return;
    updateDriverMap();
    updateLocationStatus(saved?.location_saved===false?'موقعك ظاهر على الخريطة. السيرفر احتفظ بالقراءة الأدق أو الأحدث.':'تمت مشاركة موقعك · الدقة حوالي '+Math.ceil(accuracy)+' متر');
  }catch(error){if(generation===gpsGeneration&&lastLocation<Date.now()-15000)updateLocationStatus(error.message||'تعذر تحديد الموقع. حاول تاني.')}
  finally{driverGpsBusy=false}
}
function showMyLocationOnMap(id){
  if(id==='driver-map')return locateDriverNow();
  const map=mapViews.find(m=>m.getContainer().id===id);
  if(!map||!navigator.geolocation){alert('GPS غير متاح على هذا الجهاز');return}
  expandMap(map);
  if(map._gpsWatch!=null)navigator.geolocation.clearWatch(map._gpsWatch);
  let first=true;
  map._gpsWatch=navigator.geolocation.watchPosition(pos=>{
    if(!mapViews.includes(map))return;
    const coords=[pos.coords.latitude,pos.coords.longitude];
    if(!map._gpsMarker)map._gpsMarker=L.circleMarker(coords,{radius:11,color:'#fff',weight:4,fillColor:'#1686ef',fillOpacity:1,className:'live-gps-dot'}).addTo(map).bindPopup('موقعي الحالي');
    else map._gpsMarker.setLatLng(coords);
    if(first){map.flyTo(coords,17,{duration:0.7});first=false}
  },()=>alert('تعذر الوصول إلى موقعك. فعّل GPS واسمح للموقع بالوصول.'),{enableHighAccuracy:true,maximumAge:3000,timeout:15000});
}
let googleMapsReadyPromise=null;
function loadGoogleMaps(){
  if(googleMapsReadyPromise)return googleMapsReadyPromise;
  googleMapsReadyPromise=(window.appFetchWithTimeout||fetch)('/api/maps-config',{},10000).then(r=>r.ok?r.json():{}).then(config=>{
    const key=config.google_maps_key;
    if(!key)return false;
    const googleReady=window.google?.maps?Promise.resolve():new Promise((resolve,reject)=>{
      const callback='__wallahGoogleMapsReady';
      const timer=setTimeout(()=>reject(new Error('Google Maps timed out')),15000);
      window[callback]=()=>{clearTimeout(timer);delete window[callback];resolve()};
      const script=document.createElement('script');
      script.src='https://maps.googleapis.com/maps/api/js?key='+encodeURIComponent(key)+'&v=weekly&language=ar&region=EG&loading=async&callback='+callback;
      script.async=true;
      script.onerror=()=>{clearTimeout(timer);delete window[callback];reject(new Error('Google Maps unavailable'))};
      document.head.appendChild(script);
    });
    return googleReady.then(()=>new Promise((resolve,reject)=>{
      if(L.gridLayer?.googleMutant)return resolve(true);
      const script=document.createElement('script');
      script.src='https://unpkg.com/leaflet.gridlayer.googlemutant@latest/Leaflet.GoogleMutant.js';
      script.onload=()=>resolve(!!L.gridLayer?.googleMutant);
      script.onerror=()=>reject(new Error('Google map adapter unavailable'));
      document.head.appendChild(script);
    }));
  }).catch(()=>false);
  return googleMapsReadyPromise;
}
let customerMapLabels;
function loadCustomerMapLabels(){
  if(customerMapLabels)return customerMapLabels;
  const library=new Promise((resolve,reject)=>{
    const script=document.createElement('script');
    script.src='https://unpkg.com/protomaps-leaflet@5.0.0/dist/protomaps-leaflet.js';
    script.onload=()=>resolve(window.protomapsL);
    script.onerror=()=>{script.remove();reject(new Error('Map labels unavailable'))};
    document.head.appendChild(script);
  });
  const tiles=fetch('https://tiles.openfreemap.org/planet').then(response=>{
    if(!response.ok)throw new Error('Map tiles unavailable');
    return response.json();
  });
  customerMapLabels=Promise.all([library,tiles]).catch(error=>{
    customerMapLabels=null;
    throw error;
  });
  return customerMapLabels;
}

async function showCustomerStreetDetails(map){
  try{
    const [renderer,tiles]=await loadCustomerMapLabels();
    if(!isMapMounted(map)||map.getContainer().dataset.mapProvider==='google')return;
    const pane=map.createPane('customerStreetDetails');
    pane.style.zIndex='250';
    pane.style.pointerEvents='none';
    const labelProps=['name:ar','name','name:en'];
    const hasName=feature=>labelProps.some(key=>typeof feature.props[key]==='string'&&feature.props[key].trim());
    const placeLabel=new renderer.CenteredTextSymbolizer({
      labelProps,font:'600 13px sans-serif',fill:'#263747',stroke:'#fff',width:3
    });
    const streetLabel=new renderer.LineLabelSymbolizer({
      labelProps,font:'500 12px sans-serif',fill:'#324351',stroke:'#fff',width:3
    });
    const isMajorStreet=feature=>['motorway','trunk','primary','secondary','tertiary'].includes(feature.props.class);
    const landmarkLabel=new renderer.CenteredTextSymbolizer({
      labelProps,font:'600 12px sans-serif',fill:'#075d50',stroke:'#fff',width:3
    });
    const houseNumberLabel=new renderer.CenteredTextSymbolizer({
      labelProps:['housenumber'],font:'500 11px sans-serif',fill:'#59534e',stroke:'#fff',width:2
    });
    const waterwayLabel=new renderer.LineLabelSymbolizer({
      labelProps,font:'500 12px sans-serif',fill:'#176287',stroke:'#fff',width:2
    });
    const usefulLandmarkTypes=new Set([
      'place_of_worship','religious','mosque','church','school','college',
      'hospital','clinic','doctors','pharmacy','station','railway',
      'townhall','police','post','post_office','community_centre','archaeological_site',
      'historic','monument','museum','attraction','bridge','bus','bus_station',
      'fuel','bank','atm','marketplace','park','university','library'
    ]);
    const isUsefulLandmark=feature=>hasName(feature)&&(
      usefulLandmarkTypes.has(feature.props.class)||usefulLandmarkTypes.has(feature.props.subclass)
    );
    const layer=renderer.leafletLayer({
      url:tiles.tiles[0],maxDataZoom:tiles.maxzoom,levelDiff:0,
      minZoom:13,maxZoom:21,pane:'customerStreetDetails',
      attribution:'<a href="https://openfreemap.org/">OpenFreeMap</a> · <a href="https://openmaptiles.org/">OpenMapTiles</a> · © <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a>',
      labelRules:[
        {dataLayer:'place',minzoom:13,maxzoom:18,symbolizer:placeLabel,filter:(_zoom,feature)=>hasName(feature)},
        {dataLayer:'poi',minzoom:15,symbolizer:landmarkLabel,
          filter:(_zoom,feature)=>isUsefulLandmark(feature)},
        {dataLayer:'transportation_name',minzoom:15,symbolizer:streetLabel,
          filter:(zoom,feature)=>hasName(feature)&&(zoom>=16||isMajorStreet(feature))},
        {dataLayer:'poi',minzoom:16,symbolizer:landmarkLabel,
          filter:(_zoom,feature)=>hasName(feature)&&!isUsefulLandmark(feature)},
        {dataLayer:'waterway',minzoom:16,symbolizer:waterwayLabel,
          filter:(_zoom,feature)=>hasName(feature)},
        {dataLayer:'housenumber',minzoom:19,symbolizer:houseNumberLabel}
      ]
    });
    layer.addTo(map);
    map._customerStreetDetails=layer;
    layer.once('tileload',()=>{map.getContainer().dataset.mapLabels='active'});
  }catch(error){
    // The standard map and delivery pin remain usable while labels are unavailable.
  }
}

// Settlement centers: Open Admin Data (CC BY 4.0). Landmarks: OpenStreetMap.
const localCustomerMapPlaces=[
  ['البدرشين',29.8513,31.2744],
  ['أبو رجوان البحري',29.812,31.279],
  ['أبو رجوان القبلي',29.78,31.262],
  ['أبو صير',29.899,31.215],
  ['الشنباب',29.821,31.241],
  ['الشوبك الغربي',29.79166,31.27562],
  ['الطرفاية',29.828,31.277],
  ['العزيزية',29.873,31.25],
  ['المرازيق',29.81135,31.26547],
  ['دهشور',29.7513,31.2408],
  ['زاوية دهشور',29.7496,31.23194],
  ['زهران وجابر',29.796,31.276],
  ['سقارة',29.8503,31.2283],
  ['قلعة المرازيق',29.804,31.246],
  ['مزغونة',29.739,31.256],
  ['منشأة دهشور',29.789,31.238],
  ['منشأة كاسب',29.731,31.238],
  ['ميت رهينة',29.85377,31.25381],
  ['نزلة الشوبك',29.771,31.276],
  ['متحف ميت رهينة المفتوح',29.8495393,31.2551183,16],
  ['هرم زوسر المدرج',29.87122,31.21657,16],
  ['سرابيوم سقارة',29.87602,31.20959,16]
];

function showLocalCustomerMapPlaces(map){
  const labels=L.layerGroup();
  const source='<a href="https://openadmindata.org/eg/districts/badrashain-eg2110/">Open Admin Data</a> · &copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a>';
  const update=()=>{
    labels.clearLayers();
    const zoom=map.getZoom();
    if(zoom<14||!map.hasLayer(labels))return;
    const bounds=map.getBounds();
    for(const [name,lat,lon,minZoom=14] of localCustomerMapPlaces){
      const position=[lat,lon];
      if(zoom<minZoom||!bounds.contains(position))continue;
      L.tooltip({permanent:true,interactive:false,direction:'center',opacity:0.94})
        .setLatLng(position).setContent(name).addTo(labels);
    }
  };
  labels.addTo(map);
  map.attributionControl?.addAttribution(source);
  map.on('moveend',update);
  update();
  return {labels, source, update};
}

function baseMap(id,zoom=13){
  const el=document.getElementById(id);
  if(!el)return null;
  if(!window.L){el.textContent='تعذر تحميل الخريطة الآن. تحقق من الاتصال ثم حدّث الصفحة.';return null}
  el.replaceChildren();
  const map=L.map(el,{scrollWheelZoom:false,zoomControl:false,zoomAnimation:true,fadeAnimation:true,preferCanvas:true}).setView(mapCenter,zoom);
  L.control.zoom({position:'bottomleft'}).addTo(map);
  const baseLayer=L.tileLayer('https://tile.openstreetmap.org/{z}/{x}/{y}.png',{
    maxNativeZoom:19,maxZoom:21,updateWhenIdle:true,updateWhenZooming:false,keepBuffer:1,attribution:'&copy; OpenStreetMap contributors'
  });
  const customerMap=['customer-map','pickup-map','tracking-map'].includes(id)||(tab==='customer'&&id==='trip-map');
  baseLayer.addTo(map);
  el.dataset.mapProvider='openstreetmap';
  const localPlaces=customerMap?showLocalCustomerMapPlaces(map):null;
  if(customerMap){
    map.whenReady(()=>requestAnimationFrame(()=>{
      if(isMapMounted(map))showCustomerStreetDetails(map);
    }));
  }
  // Keep the street map visible until Google imagery has actually loaded.
  let googleUpgradeScheduled=false;
  const scheduleGoogleUpgrade=()=>{
    if(googleUpgradeScheduled)return;
    googleUpgradeScheduled=true;
    setTimeout(async()=>{
      if(!isMapMounted(map)||!await loadGoogleMaps()||!isMapMounted(map))return;
      let layer;
      try{layer=L.gridLayer.googleMutant({type:'roadmap',maxZoom:21})}catch{return}
      const fallback=()=>{
        clearTimeout(timeout);
        if(!isMapMounted(map))return;
        layer.off('tileload',activate);
        if(!map.hasLayer(baseLayer))baseLayer.addTo(map);
        layer.remove();
        el.dataset.mapProvider='openstreetmap';
        if(localPlaces&&!map.hasLayer(localPlaces.labels)){
          localPlaces.labels.addTo(map);
          localPlaces.update();
          map.attributionControl?.addAttribution(localPlaces.source);
        }
        if(customerMap){
          if(map._customerStreetDetails)map._customerStreetDetails.addTo(map);
          else showCustomerStreetDetails(map);
        }
      };
      const activate=()=>{
        clearTimeout(timeout);
        if(!isMapMounted(map))return;
        el.dataset.mapProvider='google';
        baseLayer.remove();
        map._customerStreetDetails?.remove();
        if(localPlaces){
          localPlaces.labels.remove();
          map.attributionControl?.removeAttribution(localPlaces.source);
        }
      };
      const timeout=setTimeout(fallback,8000);
      layer.once('tileload',activate);
      layer.once('error',fallback);
      map.once('unload',()=>clearTimeout(timeout));
      try{layer.addTo(map)}catch{fallback()}
    },700);
  };
  baseLayer.once('load',scheduleGoogleUpgrade);
  setTimeout(scheduleGoogleUpgrade,2500);
  const external=L.control({position:'bottomright'});
  external.onAdd=()=>{
    const link=L.DomUtil.create('a','map-google-open');link.textContent='فتح في خرائط Google ↗';link.target='_blank';link.rel='noopener';
    link.setAttribute('aria-label','عرض النقطة في تطبيق خرائط جوجل');
    const update=()=>{const selected=id==='customer-map'&&chosenPoint?[chosenPoint.latitude,chosenPoint.longitude]:id==='pickup-map'&&chosenPickup?[chosenPickup.lat,chosenPickup.lon]:null;const center=map.getCenter();const lat=selected?.[0]??center.lat,lon=selected?.[1]??center.lng;link.href='https://www.google.com/maps/search/?api=1&query='+encodeURIComponent(lat+','+lon)};
    update();link.addEventListener('click',update);map.on('moveend',update);L.DomEvent.disableClickPropagation(link);return link;
  };
  if(tab==='admin')external.addTo(map);
  const locate=L.control({position:'topleft'});
  locate.onAdd=()=>{const button=L.DomUtil.create('button','map-locate');button.type='button';button.title=id==='pickup-map'&&kind==='delivery'?'حدد مكان المرسل من موقعي الحالي':id==='customer-map'&&kind==='delivery'?'اعرض موقعي لمساعدتك في تحديد مكان المستلم':'اعرض موقعي الحالي';button.setAttribute('aria-label',button.title);button.textContent='⌖';L.DomEvent.disableClickPropagation(button);L.DomEvent.on(button,'click',()=>{if(id==='pickup-map'&&typeof window.pickupCurrentLocation==='function')window.pickupCurrentLocation();else if(id==='customer-map'&&typeof window.pickCurrentLocation==='function')window.pickCurrentLocation();else showMyLocationOnMap(id)});return button};
  locate.addTo(map);
  const expand=L.control({position:'topright'});
  expand.onAdd=()=>{const button=L.DomUtil.create('button','map-expand');button.type='button';button.title='تكبير الخريطة';button.setAttribute('aria-label','تكبير الخريطة');button.textContent='⛶';L.DomEvent.disableClickPropagation(button);L.DomEvent.on(button,'click',()=>{if(el.classList.contains('map-expanded'))closeExpandedMap();else expandMap(map)});return button};
  expand.addTo(map);
  const close=document.createElement('button');close.type='button';close.className='map-close';close.textContent='✕ إغلاق الخريطة';close.setAttribute('aria-label','إغلاق الخريطة');close.addEventListener('click',e=>{e.stopPropagation();closeExpandedMap()});el.appendChild(close);
  if(id==='driver-map')installDriverFollow(map);
  mapViews.push(map);
  requestAnimationFrame(()=>{if(isMapMounted(map))map.invalidateSize()});
  return map;
}
function point(map,lat,lon,title,color='#087b5b',target=map){
  if(!Number.isFinite(Number(lat))||!Number.isFinite(Number(lon)))return null;
  return L.circleMarker([Number(lat),Number(lon)],{radius:10,color:'#fff',weight:2,fillColor:color,fillOpacity:1}).addTo(target).bindPopup(title);
}
function showMapPoints(map,points,options={}){
  if(points.length===1)map.setView(points[0],15,options);
  else if(points.length>1)map.fitBounds(points,{padding:[30,30],maxZoom:15,...options});
}
window.showNearbyMapRoads=async()=>{
  const map=mapViews.find(view=>view.getContainer().id==='customer-map');
  const status=document.getElementById('map-roads-status');
  if(!map||!status)return;
  if(map.getZoom()<14){status.textContent='كبّر الخريطة على القرية أو الحارة أولاً.';return}
  status.textContent='جارٍ تحميل الشوارع والحارات حول الجزء الظاهر من الخريطة…';
  const center=map.getCenter();
  try{
    const response=await (window.appFetchWithTimeout||fetch)('/api/map-roads?lat='+center.lat.toFixed(5)+'&lon='+center.lng.toFixed(5),{},10000);
    const data=await response.json();
    if(!response.ok)throw Error(data.error||'تعذر تحميل الشوارع');
    if(map._roadOverlay)map.removeLayer(map._roadOverlay);
    const layer=L.layerGroup().addTo(map);
    map._roadOverlay=layer;
    for(const road of data.roads){
      const line=L.polyline(road.points,{color:'#d12e43',weight:5,opacity:0.8}).addTo(layer);
      const name=road.name||'حارة غير مسماة على الخريطة';
      line.bindTooltip(name);
      line.on('click',e=>{
        L.DomEvent.stopPropagation(e);
        window.setCustomerMapPoint(e.latlng.lat,e.latlng.lng,
          road.name?road.name+'، البدرشين':'حارة محددة على الخريطة، البدرشين');
        status.textContent='تم تحديد '+name+' — راجع العلامة وأضف رقم المنزل أو علامة مميزة.';
      });
    }
    status.textContent=data.roads.length?
      'ظهر '+data.roads.length+' شارعًا وحارة مسجلة في هذا الجزء. اضغط على الخط لتحديد مكانك الدقيق، وحرّك الخريطة ثم كرر البحث لباقي القرية.':
      'لا توجد شوارع مسجلة في هذا الجزء؛ حدد المكان يدويًا وأضف علامة مميزة.';
  }catch(error){status.textContent=error.message||'تعذر تحميل الشوارع'}
};
let leafletReady=null,mapInitVersion=0;
function ensureLeaflet(){
 if(window.L)return Promise.resolve();
 if(!leafletReady)leafletReady=new Promise((resolve,reject)=>{
  const script=document.createElement('script');let settled=false;
  const finish=error=>{if(settled)return;settled=true;clearTimeout(timer);if(error){script.remove();leafletReady=null;reject(error)}else resolve()};
  const timer=setTimeout(()=>finish(new Error('تعذر تحميل الخريطة؛ اضغط إعادة المحاولة.')),12000);
  script.src='/leaflet.js?v=1.9.4';script.onload=()=>finish(window.L?null:new Error('تعذر تشغيل الخريطة'));script.onerror=()=>finish(new Error('تعذر تحميل الخريطة؛ تحقق من اتصال الإنترنت.'));document.head.append(script);
 });
 return leafletReady;
}
function showMapLoadError(error){document.querySelectorAll('.map:not(.leaflet-container)').forEach(el=>{el.replaceChildren();const message=document.createElement('p');message.textContent=error.message||'تعذر تحميل الخريطة';const retry=document.createElement('button');retry.type='button';retry.textContent='إعادة تحميل الخريطة';retry.onclick=()=>{el.replaceChildren();initMaps()};el.append(message,retry)})}

function requestDriverRoadRoute(map,origin,target){
  if(!origin||!target||target.lat==null||target.lon==null){
    map._driverRouteController?.abort();
    if(map._driverRouteLayer){map.removeLayer(map._driverRouteLayer);map._driverRouteLayer=null}
    map._driverRouteDetails=null;
    map._driverRouteTargetKey='';
    map._driverRouteOrigin=null;
    return;
  }
  const destination=[Number(target.lat),Number(target.lon)];
  if(!destination.every(Number.isFinite))return;
  const targetKey=destination.map(v=>v.toFixed(5)).join(',')+':'+(target.label||'');
  const changedTarget=map._driverRouteTargetKey!==targetKey;
  if(changedTarget){
    map._driverRouteController?.abort();
    map._driverRouteBusy=false;map._driverRouteDetails=null;
    if(map._driverRouteLayer){map.removeLayer(map._driverRouteLayer);map._driverRouteLayer=null}
    map._driverRouteTargetKey=targetKey;
    map._driverRouteOrigin=null;
    map._driverRouteLastAt=0;
  }
  if(map._driverRouteBusy)return;
  const originLatLng=L.latLng(origin[0],origin[1]),last=map._driverRouteOrigin;
  const moved=!last||map.distance(last,originLatLng)>=80;
  const now=Date.now();
  if(!changedTarget&&now-map._driverRouteLastAt<25000)return;
  if(!changedTarget&&!moved&&now-map._driverRouteLastAt<45000)return;
  map._driverRouteLastAt=now;
  map._driverRouteOrigin=originLatLng;
  map._driverRouteBusy=true;
  const controller=new AbortController();
  map._driverRouteController=controller;
  const routeTimer=setTimeout(()=>controller.abort(),10000);
  const coords=origin[1]+','+origin[0]+';'+destination[1]+','+destination[0];
  const url='https://router.project-osrm.org/route/v1/driving/'+coords+'?overview=full&geometries=geojson&steps=false&alternatives=false';
  fetch(url,{signal:controller.signal,mode:'cors',credentials:'omit'})
    .then(response=>{if(!response.ok)throw Error('route request failed');return response.json()})
    .then(data=>{
      if(controller.signal.aborted||map._driverRouteTargetKey!==targetKey)return;
      const coordinates=data?.routes?.[0]?.geometry?.coordinates;
      if(!Array.isArray(coordinates)||coordinates.length<2)throw Error('route geometry unavailable');
      const points=coordinates.map(pair=>[Number(pair[1]),Number(pair[0])]).filter(pair=>pair.every(Number.isFinite));
      if(points.length<2)throw Error('invalid route geometry');
      const layer=L.layerGroup();
      L.polyline(points,{color:'#fff',weight:10,opacity:.96,lineCap:'round',lineJoin:'round'}).addTo(layer);
      L.polyline(points,{color:'#e84b36',weight:6,opacity:.96,lineCap:'round',lineJoin:'round'}).addTo(layer);
      layer.addTo(map);
      if(map._driverRouteLayer)map.removeLayer(map._driverRouteLayer);
      map._driverRouteLayer=layer;
      map._driverRouteDetails={duration:Number(data.routes[0].duration),at:Date.now(),targetKey};
      map._onRouteDetails?.();
    })
    .catch(error=>{if(map._driverRouteController===controller){map._driverRouteDetails=null;map._onRouteDetails?.()}if(error.name!=='AbortError')console.warn('تعذر تحديث مسار الطيار',error)})
    .finally(()=>{clearTimeout(routeTimer);if(map._driverRouteController===controller){map._driverRouteBusy=false;map._driverRouteController=null}});
}
// Leaflet maps are north-up. Use course over ground, never the bearing to the delivery.
function driverMotion(previous,fix){
  const {latitude:lat,longitude:lon,speed,heading,accuracy}=fix.coords, time=fix.timestamp;
  if(previous&&time<previous.time)return previous;
  const recent=previous&&time-previous.time<30000;
  const current={lat,lon,time,accuracy};
  let anchor=recent&&time-previous.anchor.time<30000?previous.anchor:current;
  let course=recent?previous.course:null;
  const north=(lat-anchor.lat)*111195;
  const east=(lon-anchor.lon)*111195*Math.cos(lat*Math.PI/180);
  const distance=Math.hypot(north,east);
  const moving=!Number.isFinite(speed)||speed>=0.6;
  if(moving&&Number.isFinite(heading)&&heading>=0&&heading<360&&accuracy<=50){
    course=heading;anchor=current;
  }else if(!moving){
    anchor=current;
  }else if(distance>=Math.max(3,Math.max(accuracy,anchor.accuracy)*0.8)){
    if(accuracy<=50&&anchor.accuracy<=50&&distance<=55*(time-anchor.time)/1000+accuracy+anchor.accuracy){
      course=(Math.atan2(east,north)*180/Math.PI+360)%360;
    }
    anchor=current;
  }
  return {...current,anchor,course};
}
// Keep the GPS marker behind the centre in the direction of travel.
function followDriver(map,position,course,reset=false){
  if(!map.getSize||!map.project||!map.unproject){map.setView?.(position,17);return}
  map._latestDriverView={position,course};
  if(map._driverDragging||map._driverResume)return;
  const size=map.getSize();
  if(!size.x||!size.y)return;
  const initial=reset||!map._driverFollowing;
  const zoom=initial?17:map.getZoom();
  const centre=map.project(position,zoom);
  if(Number.isFinite(course)){
    const rad=course*Math.PI/180;
    const lead=Math.max(0,Math.min(size.x,size.y)*0.19);
    centre.x+=Math.sin(rad)*lead;
    centre.y-=Math.cos(rad)*lead;
  }
  const target=map.unproject(centre,zoom);
  if(!initial&&map.getCenter().distanceTo(target)<0.5)return;
  const jump=initial||!map.getBounds().contains(position);
  map._driverFollowing=true;
  map.setView(target,zoom,{animate:!jump,pan:{animate:!jump,duration:0.75,easeLinearity:1}});
}
function installDriverFollow(map){
  map.on('dragstart',()=>{
    clearTimeout(map._driverResume);map._driverResume=null;map._driverDragging=true;
  });
  map.on('dragend',()=>{
    map._driverDragging=false;
    map._driverResume=setTimeout(()=>{
      map._driverResume=null;
      const last=map._latestDriverView;
      if(last)followDriver(map,last.position,last.course);
    },5000);
  });
  map.on('unload',()=>clearTimeout(map._driverResume));
}
function displayDriverFix(fix){
  const last=driverLocalFix?.motion;
  if(last&&fix.timestamp<last.time)return;
  if(last&&fix.timestamp-last.time<15000&&fix.coords.accuracy>Math.max(40,last.accuracy*2))return;
  if(last&&fix.timestamp-last.time<15000){
    const jump=111195*Math.hypot(fix.coords.latitude-last.lat,(fix.coords.longitude-last.lon)*Math.cos(last.lat*Math.PI/180));
    if(jump>55*(fix.timestamp-last.time)/1000+last.accuracy+fix.coords.accuracy+30)return;
  }
  const motion=driverMotion(last,fix);
  driverLocalFix={lat:motion.lat,lon:motion.lon,gps_accuracy:motion.accuracy,location_at:new Date(motion.time).toISOString(),motion};
  const map=mapViews.find(m=>m.getContainer().id==='driver-map');
  if(!map)return;
  const pos=[motion.lat,motion.lon];
  if(!map._driverMarker){updateDriverMap();return}
  moveDriverMarker(map,pos,motion.course);
  followDriver(map,pos,motion.course);
}
function driverArrowIcon(){
  return L.divIcon({className:'driver-direction-arrow',iconSize:[48,48],iconAnchor:[24,24],
    html:'<svg role="img" aria-label="سهم موقع الطيار" width="48" height="48" viewBox="0 0 48 48" style="display:block;overflow:visible;filter:drop-shadow(0 2px 3px #10357555)"><circle cx="24" cy="24" r="22" fill="#147aff" opacity=".13"/><circle class="gps-dot" cx="24" cy="24" r="10" fill="#1375f5" stroke="white" stroke-width="3"/><g class="gps-course" style="opacity:0;transform-origin:24px 24px"><path d="M22 5Q24 1 26 5L42 39Q43 42 40 41L24 34 8 41Q5 42 6 39Z" fill="#095cdc" stroke="white" stroke-width="3" stroke-linejoin="round"/><path d="M24 7 24 32 9 38Z" fill="#299dff"/></g></svg>'});
}
function turnDriverArrow(marker,course){
  const root=marker.getElement?.(),arrow=root?.querySelector('.gps-course');
  if(!arrow)return;
  if(!Number.isFinite(course)){
    root.querySelector('.gps-dot').style.opacity='1';arrow.style.opacity='0';marker._courseAngle=null;return;
  }
  const old=marker._courseAngle;
  const angle=old==null?course:old+((course-old%360+540)%360-180);
  marker._courseAngle=angle;
  root.querySelector('.gps-dot').style.opacity='0';
  arrow.style.transition=old==null?'none':'transform 280ms ease-out';
  arrow.style.transform='rotate('+angle+'deg)';
  arrow.style.opacity='1';
}
function moveDriverMarker(map,position,course){
  if(!position||!position.every(Number.isFinite))return;
  if(!map._driverMarker){
    const icon=driverArrowIcon();
    map._driverMarker=L.marker(position,{icon,keyboard:false,zIndexOffset:1000}).addTo(map).bindPopup('موقع الطيار الحالي',{autoPan:false});
    turnDriverArrow(map._driverMarker,course);
    return;
  }
  const marker=map._driverMarker;
  turnDriverArrow(marker,course);
  const from=marker.getLatLng(),to=L.latLng(position[0],position[1]);
  const distance=map.distance(from,to);
  if(map._driverMoveFrame)cancelAnimationFrame(map._driverMoveFrame);
  map._driverMoveFrame=0;
  if(distance<0.5||distance>150){marker.setLatLng(to);return}
  let startedAt;
  const animate=now=>{
    if(map._driverMarker!==marker||!marker.getElement?.())return;
    startedAt??=now;
    const t=Math.min(1,(now-startedAt)/750);
    marker.setLatLng([from.lat+(to.lat-from.lat)*t,from.lng+(to.lng-from.lng)*t]);
    if(t<1)map._driverMoveFrame=requestAnimationFrame(animate);else map._driverMoveFrame=0;
  };
  map._driverMoveFrame=requestAnimationFrame(animate);
}
function updateDriverMap(){
  const map=mapViews.find(m=>m.getContainer().id==='driver-map');
  if(!map||!state||tab!=='driver')return;
  if(!map._driverOverlay)map._driverOverlay=L.layerGroup().addTo(map);
  const positions=[],active=state.orders.filter(o=>!['cancelled','delivered','returned'].includes(o.status));
  const current=active.find(o=>['assigned','ready','picked_up','on_way','returning'].includes(o.status));
  const chosen=active.find(o=>o.id===selectedTripId)||current||active.find(o=>o.status==='offered');
  const order=current||chosen;
  const orderKey=order?order.id+':'+order.status+':'+Boolean(order.shop_anywhere):'empty';
  if(map._driverOrderKey!==orderKey){
    map._driverOverlay.clearLayers();
    map._driverOrderKey=orderKey;
    for(const o of (current?[current]:chosen?[chosen]:active)){
      const popup='<strong>طلب #'+(o.order_number??o.id)+'</strong> · '+esc(o.area)+'<br>'+esc(o.address)+'<br><button type="button" onclick="openTrip('+o.id+')">تفاصيل الطلب</button>'+(o.status==='offered'?'<button type="button" onclick="act('+o.id+',&#39;accept_offer&#39;)">قبول</button>':'');
      if(o.pickup_lat!=null){point(map,o.pickup_lat,o.pickup_lon,'استلام من '+esc(o.shop_anywhere?o.pickup:o.merchant_name||o.pickup),'#2864c5',map._driverOverlay);positions.push([Number(o.pickup_lat),Number(o.pickup_lon)])}
      if(o.latitude!=null&&o.longitude!=null){point(map,o.latitude,o.longitude,popup,'#e58029',map._driverOverlay);if(current)positions.push([Number(o.latitude),Number(o.longitude)])}
    }
  }else if(order){
    if(order.pickup_lat!=null)positions.push([Number(order.pickup_lat),Number(order.pickup_lon)]);
    if(current&&order.latitude!=null&&order.longitude!=null)positions.push([Number(order.latitude),Number(order.longitude)]);
  }
  const remote=state.driver_profile;
  const profile=typeof driverLocalFix!=='undefined'&&driverLocalFix&&(Date.now()-Date.parse(driverLocalFix.location_at)<20000||Date.parse(driverLocalFix.location_at)>(Date.parse(remote?.location_at)||0))?driverLocalFix:remote;
  const age=Date.now()-Date.parse(profile?.location_at);
  // Older responses omit location_at. Only use them right after a local fix.
  const fresh=profile?.location_at===undefined
    ? typeof lastLocation==='number' && Date.now()-lastLocation<15000
    : age>=-60000 && age<120000;
  const driverPosition=fresh&&profile?.lat!=null&&profile?.lon!=null?[Number(profile.lat),Number(profile.lon)]:null;
  if(driverPosition){
    moveDriverMarker(map,driverPosition,profile.motion?.course);positions.push(driverPosition);
    map._driverMarker?.setPopupContent(profile.gps_accuracy?'دقة الموقع حوالي '+Math.ceil(profile.gps_accuracy)+' متر':'آخر موقع مسجل. اضغط ⌖ لتحديثه.');
  }
  else if(map._driverMarker){map.removeLayer(map._driverMarker);map._driverMarker=null}
  const target=current&&tripRouteTarget(current);
  if(target&&target.lat!=null&&target.lon!=null)positions.push([Number(target.lat),Number(target.lon)]);
  if(!driverGuidanceDialog?.open)requestDriverRoadRoute(map,driverPosition,target);
  const viewKey=(current?current.id+':'+current.status:chosen?chosen.id+':'+chosen.status:'empty')+':gps'+Boolean(driverPosition);
  if(driverPosition)followDriver(map,driverPosition,profile.motion?.course);
  else if(map._driverViewKey!==viewKey){
    map._latestDriverView=null;map._driverFollowing=false;
    showMapPoints(map,positions);
  }
  map._driverViewKey=viewKey;
}

async function initMaps(){
  const version=++mapInitVersion;
  if(!state||!document.querySelector('.map'))return;
  try{await ensureLeaflet()}catch(e){showMapLoadError(e);return}
  if(version!==mapInitVersion||!state)return;
  if(tab==='admin')void initMerchantEditMap();
  const tripMap=baseMap('trip-map');
  if(tripMap){
    const active=state.orders.filter(o=>!['cancelled','delivered','returned'].includes(o.status));
    const o=state.orders.find(o=>o.id===selectedTripId)||(tab==='driver'?active.find(o=>['assigned','ready','picked_up','on_way','returning'].includes(o.status)):null);
    const positions=[];
    if(o){for(const [lat,lon,label,color] of [[o.pickup_lat,o.pickup_lon,'الاستلام: '+esc(o.merchant_address||o.pickup),'#2864c5'],[o.latitude,o.longitude,'التسليم: '+esc(o.address),'#e58029'],[o.driver_lat,o.driver_lon,'آخر موقع للطيار: '+esc(o.driver_location_at||''),'#087b5b']]){if(lat!=null&&lon!=null){point(tripMap,lat,lon,label,color);positions.push([lat,lon])}}}
    showMapPoints(tripMap,positions);
    if(o)drawTripRoute(tripMap,o);
  }
  if(tab==='customer'){
    const map=baseMap('customer-map',16);
    const pickupMap=kind==='products'?null:baseMap('pickup-map',16);
    if(map||pickupMap){
      let marker=null;
      let pickupMarker=null;
      const choose=(latlng,mode='destination')=>{
        if(mode==='pickup'&&pickupMap){
          chosenPickup={lat:latlng.lat,lon:latlng.lng};
          if(pickupMarker)pickupMarker.setLatLng(latlng);
          else pickupMarker=point(pickupMap,latlng.lat,latlng.lng,'مكان الاستلام','#2864c5');
          const label=document.getElementById('selected-pickup');
          if(label)label.textContent='تم تحديد مكان الانطلاق';const pickup=document.getElementById('pickup');if(pickup&&!pickup.value.trim())pickup.value='نقطة الانطلاق على الخريطة';
        }else if(map){
          chosenPoint={latitude:latlng.lat,longitude:latlng.lng};
          if(marker)marker.setLatLng(latlng);
          else marker=point(map,latlng.lat,latlng.lng,'عنوان العميل','#e58029');
          const label=document.getElementById('selected-point');
          if(label)label.textContent='تم تحديد المكان على الخريطة';if(kind!=='products'){const address=document.getElementById('address'),destination=document.getElementById('destination');if(address&&!address.value.trim())address.value='الوجهة على الخريطة';if(destination&&!destination.value.trim())destination.value='الوجهة على الخريطة'}
        }
        window.refreshRouteQuote?.();
      };
      window.clearCustomerMapPoint=()=>{
        chosenPoint=null;
        destinationRequest++;
        if(marker){map.removeLayer(marker);marker=null}
        const selected=document.getElementById('selected-point');
        if(selected)selected.textContent='اختر نتيجة البحث أو المس الموقع الصحيح على الخريطة';
        window.refreshRouteQuote?.();
      };
      window.setCustomerMapPoint=(lat,lon,label)=>{
        const point=validMapPoint(lat,lon);
        if(!point||!map||!mapViews.includes(map))return;
        choose({lat:point.lat,lng:point.lon},'destination');
        const address=document.getElementById('address'),destination=document.getElementById('destination');
        if(address)address.value=label;
        if(destination)destination.value=label;
        const area=document.getElementById('area');
        if(area){
          const name=String(label||'');
          const match=(state.areas||[]).find(v=>v!=='مدينة البدرشين'&&name.includes(v))||(name.includes('البدرشين')?'مدينة البدرشين':null);
          if(match){area.value=match;area.dispatchEvent(new Event('change'))}
        }
        const chosen=document.getElementById('selected-point');
        if(chosen)chosen.textContent='📍 '+label;
        map.flyTo([point.lat,point.lon],18,{duration:0.6});
      };
      window.setCustomerPickupPoint=(lat,lon,label)=>{
        const p=validMapPoint(lat,lon);
        if(!p||!pickupMap||!mapViews.includes(pickupMap))return;
        choose({lat:p.lat,lng:p.lon},'pickup');
        const input=document.getElementById('pickup');
        if(input)input.value=label;
        const chosen=document.getElementById('selected-pickup');
        if(chosen)chosen.textContent='📍 '+label;
        pickupMap.flyTo([p.lat,p.lon],18,{duration:0.6});
      };
      window.selectMapPinMode=mode=>{mapPinMode=mode;(mode==='pickup'&&pickupMap?pickupMap:map)?.getContainer().scrollIntoView({behavior:'smooth',block:'center'});const label=document.getElementById(mode==='pickup'?'selected-pickup':'selected-point');if(label)label.textContent=mode==='pickup'?'المس الخريطة لتحديد الاستلام':'المس الخريطة لتحديد الوجهة'};
      map?.on('click',e=>{
        choose(e.latlng,'destination');
        const selected=document.getElementById('selected-point');
        if(selected)selected.textContent='📍 النقطة المحددة يدويًا — راجع العنوان المكتوب قبل تأكيد الطلب';
      });
      if(pickupMap)pickupMap.on('click',e=>choose(e.latlng,'pickup'));
      if(chosenPoint&&map)choose({lat:chosenPoint.latitude,lng:chosenPoint.longitude},'destination')
      if(chosenPickup&&pickupMap)choose({lat:chosenPickup.lat,lng:chosenPickup.lon},'pickup')
      if(chosenPoint&&isMapMounted(map))map.setView([chosenPoint.latitude,chosenPoint.longitude],18);
      if(chosenPickup&&isMapMounted(pickupMap))pickupMap.setView([chosenPickup.lat,chosenPickup.lon],18);
      let destinationRequest = 0;
      let pickupRequest = 0;
      async function locateCheckoutPoint(target, automatic = false) {
        const pickup = target === 'pickup';
        const targetMap = pickup ? pickupMap : map;
        const previous = pickup ? chosenPickup : chosenPoint;
        if (!targetMap || (automatic && previous)) return;
        const request = pickup ? ++pickupRequest : ++destinationRequest;
        const label = document.getElementById(pickup ? 'selected-pickup' : 'selected-point');
        const isCurrent = () => isMapMounted(targetMap) &&
          request === (pickup ? pickupRequest : destinationRequest) &&
          previous === (pickup ? chosenPickup : chosenPoint);
        if (label) label.textContent = 'جارٍ تحديد موقعك بدقة…';
        try {
          const position = await getPreciseCustomerLocation();
          if (!isCurrent()) return;
          const pos = {lat: position.coords.latitude, lng: position.coords.longitude};
          choose(pos, target);
          if (label) label.textContent = '📍 تم تحديد موقعك تلقائيًا · الدقة نحو ' + Math.ceil(position.coords.accuracy) + ' متر';
          targetMap.flyTo(pos, 19, {duration: 0.7});
        } catch (error) {
          if (label && isCurrent()) label.textContent = error.message;
        }
      }
      window.pickCurrentLocation = () => locateCheckoutPoint('destination');
      window.pickupCurrentLocation = () => locateCheckoutPoint('pickup');
      if (customerView === 'checkout' && !autoCheckoutLocationAttempted &&
          (kind === 'products' ? map && addressMode === 'gps' : pickupMap)) {
        autoCheckoutLocationAttempted = true;
        locateCheckoutPoint(kind === 'products' ? 'destination' : 'pickup', true);
      }
    }
    const track=baseMap('tracking-map');
    if(track)updateCustomerTrackingMap();
  }else if(tab==='admin'){
    initMerchantLocationMap();
    const map=baseMap('admin-map');
    if(map)refreshAdminLiveMap(true);
  }else if(tab==='driver'){
    const map=baseMap('driver-map');
    if(map)updateDriverMap();
  }
}

function customerTrackingFresh(o){const at=Date.parse(o.driver_location_at||'');return Number.isFinite(at)&&Date.now()-at<120000&&Date.now()>=at-60000}
function customerArrivalText(o,route){
 if(!['assigned','ready','picked_up','on_way','returning'].includes(o.status))return 'سيظهر تتبع الطيار بعد قبوله الطلب.';
 if(o.driver_lat==null||o.driver_lon==null||!customerTrackingFresh(o))return 'بانتظار موقع حديث من الطيار. سنعرض حركته ووقت الوصول عند تحديث GPS.';
 const pickup=['assigned','ready'].includes(o.status),target=tripRouteTarget(o),destination=pickup?'مكان الاستلام':'إليك';
 if(!target||target.lat==null||target.lon==null)return pickup?'الطيار يجهّز طلبك؛ سيظهر وقت الوصول بعد تحديد نقطة الاستلام.':'الطيار في الطريق؛ وقت الوصول يحتاج نقطة تسليم دقيقة.';
 const road=route&&Date.now()-route.at<90000&&Number.isFinite(route.duration)&&route.duration>=0;
 let minutes;
 if(road)minutes=Math.max(1,Math.ceil(route.duration/60));
 else{const a=Number(o.driver_lat)*Math.PI/180,b=Number(target.lat)*Math.PI/180,da=b-a,dl=(Number(target.lon)-Number(o.driver_lon))*Math.PI/180,km=6371*2*Math.asin(Math.min(1,Math.sqrt(Math.sin(da/2)**2+Math.cos(a)*Math.cos(b)*Math.sin(dl/2)**2)));minutes=Math.max(1,Math.ceil(km*1.5/20*60))}
 return (pickup?'الطيار متجه للاستلام':'الطيار في طريقه إليك')+' · الوصول '+destination+' خلال نحو '+minutes+' دقيقة'+(road?' حسب مسار الطريق.':' · تقدير مبدئي.')+' الوقت تقريبي ويتغير مع الحركة والزحام.';
}
function paintCustomerArrival(map){const o=state?.orders.find(o=>o.id===trackingOrderId),el=document.getElementById('tracking-arrival');if(o&&el)el.textContent=customerArrivalText(o,map?._driverRouteDetails)}
function updateCustomerTrackingMap(){
 const map=mapViews.find(m=>m.getContainer().id==='tracking-map'),o=state?.orders.find(o=>o.id===trackingOrderId);
 if(!map||!o||tab!=='customer')return false;
 if(!map._customerStops)map._customerStops=L.layerGroup().addTo(map);
 const positions=[],stopsKey=JSON.stringify([o.id,o.pickup_lat,o.pickup_lon,o.latitude,o.longitude]);
 if(map._customerStopsKey!==stopsKey){map._customerStops.clearLayers();map._customerStopsKey=stopsKey;for(const [lat,lon,label,color] of [[o.pickup_lat,o.pickup_lon,'مكان الاستلام','#2864c5'],[o.latitude,o.longitude,'عنوان التسليم','#e58029']])if(lat!=null&&lon!=null)point(map,lat,lon,label,color,map._customerStops)}
 for(const [lat,lon] of [[o.pickup_lat,o.pickup_lon],[o.latitude,o.longitude]])if(lat!=null&&lon!=null)positions.push([Number(lat),Number(lon)]);
 const fresh=customerTrackingFresh(o),driver=o.driver_lat!=null&&o.driver_lon!=null?[Number(o.driver_lat),Number(o.driver_lon)]:null;
 if(driver&&driver.every(Number.isFinite)){
   if(map._motionOrder!==o.id){map._motionOrder=o.id;map._customerMotion=null}
   if(fresh)map._customerMotion=driverMotion(map._customerMotion,{timestamp:Date.parse(o.driver_location_at),coords:{latitude:driver[0],longitude:driver[1],accuracy:12}});
   moveDriverMarker(map,driver,fresh?map._customerMotion?.course:null);map._driverMarker.setOpacity(fresh?1:.45);map._driverMarker.setPopupContent(fresh?'موقع الطيار · يتحدث تلقائيًا':'آخر موقع للطيار · ننتظر تحديث GPS');positions.push(driver)}
 else if(map._driverMarker){map.removeLayer(map._driverMarker);map._driverMarker=null}
 map._onRouteDetails=()=>paintCustomerArrival(map);
 const target=tripRouteTarget(o);requestDriverRoadRoute(map,fresh?driver:null,target);
 const viewKey=o.id+':'+(['assigned','ready'].includes(o.status)?'pickup':'delivery')+':'+Boolean(driver);
 if(map._customerViewKey!==viewKey){showMapPoints(map,positions,{animate:false});map._customerViewKey=viewKey}
 paintCustomerArrival(map);return true;
}

function adminDriverMapCard(d){
  const photo=typeof d.photo==='string'&&/^data:image\/(jpeg|png|webp);base64,[A-Za-z0-9+/=]+$/.test(d.photo)?d.photo:'';
  const coords=Number(d.lat).toFixed(6)+', '+Number(d.lon).toFixed(6);
  return `<div dir="rtl" style="min-width:220px;display:flex;gap:12px;align-items:center">${photo?`<img src="${esc(photo)}" alt="صورة ${esc(d.name)}" style="width:72px;height:72px;border-radius:16px;object-fit:cover">`:'<span style="width:72px;height:72px;display:grid;place-items:center;background:#fff0e5;border-radius:16px">بدون صورة</span>'}<div><strong>${esc(d.name)}</strong><p style="margin:6px 0">الإحداثيات: <span dir="ltr">${coords}</span></p><small>آخر ظهور: ${esc(d.location_at||'غير مسجل')}</small></div></div>`;
}
function refreshAdminLiveMap(fitInitially=false){
  const map=mapViews.find(m=>m.getContainer().id==='admin-map');
  if(!map||!state||tab!=='admin')return false;
  if(!map._liveMarkers)map._liveMarkers=new Map();
  const seen=new Set(),positions=[];
  const update=(key,lat,lon,label,color)=>{
    if(lat==null||lon==null||!Number.isFinite(Number(lat))||!Number.isFinite(Number(lon)))return;
    const pos=[Number(lat),Number(lon)];seen.add(key);positions.push(pos);
    let marker=map._liveMarkers.get(key);
    if(marker){const old=marker.getLatLng();if(old.lat!==pos[0]||old.lng!==pos[1])marker.setLatLng(pos);if(marker.getPopup()?.getContent()!==label)marker.setPopupContent(label)}
    else{marker=point(map,pos[0],pos[1],label,color);if(key.startsWith('driver-')){marker.getPopup().options.autoPan=false;marker.on('mouseover',()=>marker.openPopup())}map._liveMarkers.set(key,marker)}
  };
  for(const m of state.merchants.filter(x=>x.active))update('merchant-'+m.id,m.lat,m.lon,'المحل '+esc(m.name)+' · '+esc(m.address),'#2864c5');
  for(const o of state.orders.filter(x=>!['cancelled','delivered','returned'].includes(x.status)))update('order-'+o.id,o.latitude,o.longitude,'طلب #'+(o.order_number??o.id)+' · '+esc(o.area)+' · '+esc(o.address),'#e58029');
  for(const d of state.drivers)update('driver-'+d.id,d.lat,d.lon,adminDriverMapCard(d),'#087b5b');
  for(const [key,marker] of map._liveMarkers)if(!seen.has(key)){map.removeLayer(marker);map._liveMarkers.delete(key)}
  if(fitInitially)showMapPoints(map,positions);
  return true;
}


function saveMerchantEditorDraft(){
  if(!state||tab!=='admin'||!document.getElementById('m-name'))return;
  merchantEditorDraft={};
  for(const id of ['m-name','m-category','m-area','m-address','m-opens-at','m-closes-at','m-store-username']){const input=document.getElementById(id);if(input)merchantEditorDraft[id]=input.value}
  const map=mapViews.find(m=>m.getContainer().id==='merchant-map');
  if(map){const center=map.getCenter();merchantMapView={lat:center.lat,lon:center.lng,zoom:map.getZoom()}}
}
function restoreMerchantEditorDraft(){
  if(!merchantEditorDraft||!state||tab!=='admin')return;
  for(const [id,value] of Object.entries(merchantEditorDraft)){const input=document.getElementById(id);if(input)input.value=value}
}
function clearMerchantEditorDraft(){
  merchantEditorDraft=null;merchantPoint=null;merchantMapView=null;
  for(const id of ['m-name','m-address','m-opens-at','m-closes-at','m-store-username','m-store-password']){const input=document.getElementById(id);if(input)input.value=''}
  const map=mapViews.find(m=>m.getContainer().id==='merchant-map');
  if(map?._merchantMarker){map.removeLayer(map._merchantMarker);map._merchantMarker=null}
  const label=document.getElementById('merchant-point');if(label)label.textContent='حرّك الخريطة ثم اضغط على موقع المحل أو اختر منتصف الخريطة.';
}
function chooseMerchantMapCenter(){
  const map=mapViews.find(m=>m.getContainer().id==='merchant-map');
  if(!map?._chooseMerchantLocation)return;
  map._chooseMerchantLocation(map.getCenter());
}
function disposeMerchantEditMap(){
  const i=mapViews.findIndex(map=>map.getContainer().id==='merchant-edit-map');
  if(i<0)return;
  const [map]=mapViews.splice(i,1);
  if(map.getContainer().classList.contains('map-expanded'))closeExpandedMap();
  map.remove();
}
async function initMerchantEditMap(){
  const element=document.getElementById('merchant-edit-map');
  if(!element?.closest('details')?.open||mapViews.some(map=>map.getContainer()===element))return;
  try{await ensureLeaflet()}catch(e){element.textContent=e.message;return}
  if(!element.isConnected||!element.closest('details').open||mapViews.some(map=>map.getContainer()===element))return;
  const map=baseMap(element.id),lat=document.getElementById('m-edit-lat'),lon=document.getElementById('m-edit-lon');
  if(!map)return;
  const saved=lat.value&&lon.value&&validMapPoint(lat.value,lon.value);
  let marker;
  if(saved){
    map.setView([saved.lat,saved.lon],17);
    marker=point(map,saved.lat,saved.lon,'موقع استلام المحل');
  }
  map.on('click',({latlng})=>{
    lat.value=latlng.lat.toFixed(6);
    lon.value=latlng.lng.toFixed(6);
    if(marker)marker.setLatLng(latlng);
    else marker=point(map,latlng.lat,latlng.lng,'موقع استلام المحل');
  });
}
function initMerchantLocationMap(){
  const map=baseMap('merchant-map');if(!map)return;
  const initial=merchantMapView||(merchantPoint?{lat:merchantPoint.lat,lon:merchantPoint.lon,zoom:17}:null);
  if(initial)map.setView([initial.lat,initial.lon],initial.zoom,{animate:false});
  const remember=()=>{const center=map.getCenter();merchantMapView={lat:center.lat,lon:center.lng,zoom:map.getZoom()}};
  map.on('moveend zoomend',remember);
  map._chooseMerchantLocation=latlng=>{
    if(!Number.isFinite(latlng.lat)||!Number.isFinite(latlng.lng))return;
    merchantPoint={lat:latlng.lat,lon:latlng.lng};
    if(map._merchantMarker)map._merchantMarker.setLatLng(latlng);
    else map._merchantMarker=point(map,latlng.lat,latlng.lng,'موقع استلام المحل','#e05f2b');
    const label=document.getElementById('merchant-point');
    if(label)label.textContent='تم تحديد موقع المحل ✓ · '+latlng.lat.toFixed(6)+'، '+latlng.lng.toFixed(6)+' · يمكنك تغيير النقطة بالضغط على الخريطة.';
    remember();
  };
  map.on('click',e=>map._chooseMerchantLocation(e.latlng));
  if(merchantPoint)map._chooseMerchantLocation({lat:merchantPoint.lat,lng:merchantPoint.lon});
  requestAnimationFrame(()=>{if(mapViews.includes(map))map.invalidateSize({pan:false})});
  return map;
}
function keepMerchantEditorOnRefresh(){
  // Refresh state and notifications without destroying an in-progress location/form edit.
  return tab==='admin'&&adminPage==='admin-merchants'&&(!Array.isArray(state.staff_permissions)||state.staff_permissions.includes('admin-merchants'))&&!!document.getElementById('m-name')&&mapViews.some(m=>m.getContainer().id==='merchant-map');
}

function locateMerchantGPS(){
 const label=document.getElementById('merchant-point'),button=document.getElementById('merchant-gps');
 if(!navigator.geolocation){if(label)label.textContent='جهازك لا يدعم تحديد الموقع. حدد المحل بالضغط على الخريطة.';return}
 if(button)button.disabled=true;
 if(label)label.textContent='جارٍ تحديد موقعك الحالي… اسمح بالوصول للموقع وتأكد من تشغيل GPS.';
 navigator.geolocation.getCurrentPosition(position=>{
  if(button)button.disabled=false;
  const map=mapViews.find(m=>m.getContainer().id==='merchant-map');
  if(!map?._chooseMerchantLocation||!document.getElementById('m-name'))return;
  const lat=position.coords.latitude,lng=position.coords.longitude;
  if(!Number.isFinite(lat)||!Number.isFinite(lng))return;
  map.setView([lat,lng],18,{animate:false});map._chooseMerchantLocation({lat,lng});
  if(label)label.textContent='تم تحديد موقع المحل ✓ · دقة الموقع حوالي '+Math.round(position.coords.accuracy)+' متر. اضغط على الخريطة لتدقيق مكان المدخل ثم احفظ المحل.';
 },error=>{if(button)button.disabled=false;if(label)label.textContent=error.code===1?'اسمح بالوصول للموقع من إعدادات المتصفح ثم أعد المحاولة، أو حدد المحل يدويًا على الخريطة.':error.code===3?'انتهت مهلة تحديد الموقع. تأكد من تشغيل GPS وأعد المحاولة.':'تعذر تحديد موقعك. شغّل GPS أو حدد مكان المحل على الخريطة.'},{enableHighAccuracy:true,maximumAge:0,timeout:20000});
}

// Foreground guidance for an accepted trip, kept outside the order panel so polling cannot replace it.
let driverGuidanceDialog=null;
function guidanceRoute(route){
  const steps=route?.legs?.flatMap(leg=>leg.steps||[]);
  if(!steps?.length||!Number.isFinite(route.duration))throw Error('تعذر قراءة تعليمات الطريق');
  const points=[],segments=[];
  let meters=0;
  for(const step of steps){
    step.startsAt=meters;
    for(const pair of step.geometry?.coordinates||[]){
      if(!Array.isArray(pair)||!pair.every(Number.isFinite))throw Error('نقاط الطريق غير صالحة');
      const point=L.latLng(pair[1],pair[0]),prev=points.at(-1);
      const length=prev?prev.distanceTo(point):0;
      if(prev&&length<0.1)continue;
      if(prev)segments.push({from:prev,to:point,start:meters,length});
      meters+=length;points.push(point);
    }
  }
  if(!segments.length)throw Error('تعذّر تحديد طريق صالح');
  return {steps,points,segments,meters,duration:route.duration};
}
function guidancePosition(route,position,last){
  let best=null;
  const xScale=Math.cos(position.lat*Math.PI/180);
  for(const s of route.segments){
    if(s.start+s.length<last-35)continue;
    const dx=(s.to.lng-s.from.lng)*xScale,dy=s.to.lat-s.from.lat;
    const t=Math.max(0,Math.min(1,(((position.lng-s.from.lng)*xScale)*dx+(position.lat-s.from.lat)*dy)/(dx*dx+dy*dy)));
    const nearest=L.latLng(s.from.lat+(s.to.lat-s.from.lat)*t,s.from.lng+(s.to.lng-s.from.lng)*t);
    const gap=position.distanceTo(nearest);
    if(!best||gap<best.gap-1)best={gap,meters:s.start+s.length*t};
  }
  return best;
}
function guidanceTurn(step){
  const m=step.maneuver;
  const directions={left:'شمال',right:'يمين','slight left':'شمال شوية','slight right':'يمين شوية','sharp left':'شمال بزاوية حادة','sharp right':'يمين بزاوية حادة'};
  if(m.type==='arrive')return 'الوصول للوجهة';
  if(m.type.includes('roundabout')||m.type==='rotary')return m.exit?'عند الميدان خُد المخرج رقم '+m.exit:'ادخل الميدان';
  let action=m.modifier==='uturn'?'لف وارجع':directions[m.modifier]?'خُد '+directions[m.modifier]:'كمّل على طول';
  return action+(step.name?' في '+step.name:'');
}
function guidanceDistance(meters){
  return meters>=1000?(meters/1000).toFixed(1)+' كم':Math.max(0,Math.round(meters/5)*5)+' متر';
}
async function startDriverGuidance(orderId){
  const active=['assigned','ready','picked_up','on_way','returning'];
  const order=()=>tab==='driver'&&state?.orders?.find(o=>o.id===orderId&&active.includes(o.status));
  const initial=order();if(!initial||driverGuidanceDialog)return;
  const dialog=document.createElement('dialog');driverGuidanceDialog=dialog;
  dialog.className='driver-guidance';dialog.dir='rtl';dialog.setAttribute('aria-label','ملاحة الطيار');
  dialog.innerHTML='<header><strong></strong><button type="button" data-close>رجوع للطلب</button></header><div class="guidance-text" role="status"></div><div class="guidance-estimate"></div><div class="guidance-map"></div><footer><a class="route-link" data-google hidden>فتح في Google Maps</a><button type="button" data-voice hidden>تشغيل الصوت</button><button type="button" data-overview>عرض الرحلة</button><button type="button" data-follow>تتبّع موقعي</button><button type="button" data-choose hidden>تأكيد الوجهة</button></footer>';
  document.body.append(dialog);dialog.showModal();
  const text=dialog.querySelector('.guidance-text'),estimate=dialog.querySelector('.guidance-estimate');
  const title=dialog.querySelector('strong'),choose=dialog.querySelector('[data-choose]');
  let map,marker,endMarker,line,watch,timer,controller,route,dest,candidate,position,stage,progress=0,lastRequest=0,fixAt=0,following=true,sequence=0;
  const ownsHistory=()=>history.state?.wallahGuidance===orderId;
  history.pushState({...history.state,wallahGuidance:orderId},'');
  const pop=()=>dialog.close();
  window.addEventListener('popstate',pop);
  dialog.addEventListener('close',()=>{
    window.removeEventListener('popstate',pop);
    if(ownsHistory())history.back();
    if(watch!=null)navigator.geolocation.clearWatch(watch);
    if(voiceOn)audio.cancel();clearInterval(timer);controller?.abort();map?.remove();dialog.remove();driverGuidanceDialog=null;
  },{once:true});
  dialog.querySelector('[data-close]').onclick=()=>dialog.close();
  const voiceBtn=dialog.querySelector('[data-voice]');
  let voiceOn=false,lastSpoken='';
  const audio=window.speechSynthesis;
  if(audio&&window.SpeechSynthesisUtterance){
    voiceBtn.hidden=false;
    voiceBtn.onclick=()=>{
      voiceOn=!voiceOn;lastSpoken='';
      voiceBtn.textContent=voiceOn?'كتم الصوت':'تشغيل الصوت';
      voiceBtn.setAttribute('aria-pressed',String(voiceOn));
      if(!voiceOn)audio.cancel();
      update();
    };
  }
  function speak(key,message){
    if(!voiceOn||lastSpoken===key)return;
    lastSpoken=key;audio.cancel();
    const cue=new window.SpeechSynthesisUtterance(message);cue.lang='ar-EG';audio.speak(cue);
  }
  const reset=()=>{
    sequence++;controller?.abort();controller=null;route=null;progress=0;lastRequest=0;
    line?.remove();line=null;estimate.textContent='';
  };
  const stops=new Map();
  function syncStop(label,lat,lon,color){
    const point=lat!=null&&lon!=null&&lat!==''&&lon!==''&&Number.isFinite(+lat)&&Number.isFinite(+lon)?L.latLng(+lat,+lon):null;
    const existing=stops.get(label);
    if(!point){existing?.remove();stops.delete(label);return}
    if(existing){
      const prev=existing.getLatLng();
      if(prev.lat!==point.lat||prev.lng!==point.lng)existing.setLatLng(point);
      return;
    }
    stops.set(label,L.circleMarker(point,{radius:9,color:'#fff',fillColor:color,fillOpacity:1})
      .addTo(map).bindTooltip(label,{permanent:true,direction:'top'}));
  }
  function showTrip(){
    following=false;map._latestDriverView=null;map._driverFollowing=false;
    const points=Array.from(stops.values(),stop=>stop.getLatLng());
    if(position)points.push(position);
    if(candidate)points.push(candidate);
    if(route)points.push(...route.points.filter((_,i)=>i%20===0));
    showMapPoints(map,points);
  }
  dialog.querySelector('[data-overview]').onclick=showTrip;
  const external=dialog.querySelector('[data-google]');
  function updateGoogleLink(o){
    const url=driverGoogleMapsUrl(o,dest);
    external.hidden=!url;
    if(url)external.href=url;else external.removeAttribute('href');
  }
  function updateTarget(o){
    syncStop('مكان الاستلام',o.shop_anywhere?null:o.pickup_lat,o.pickup_lon,'#2864c5');
    syncStop('عنوان العميل',o.latitude,o.longitude,'#e35a29');
    const t=tripRouteTarget(o);
    const key=JSON.stringify([t?.label,t?.lat,t?.lon,Boolean(o.shop_anywhere)]);
    if(stage===key)return;
    stage=key;reset();endMarker?.remove();endMarker=null;candidate=null;choose.hidden=true;
    dest=t?.lat!=null&&t?.lon!=null&&[+t.lat,+t.lon].every(Number.isFinite)?L.latLng(+t.lat,+t.lon):null;
    updateGoogleLink(o);
    title.textContent=t?.label||'اختيار سوبر ماركت';
    if(!dest)text.textContent=(o.shop_anywhere&&!t?'اختار السوبر ماركت':'حدّد الوجهة')+' على الخريطة ثم اضغط تأكيد الوجهة'+(t?' · '+(['picked_up','on_way'].includes(o.status)?o.address||'':o.merchant_address||o.pickup||''):'');
  }
  async function getRoute(){
    if(controller||Date.now()-lastRequest<6000)return;
    const generation=sequence,request=new AbortController();controller=request;lastRequest=Date.now();
    const timeout=setTimeout(()=>request.abort(),12000);
    const coords=position.lng+','+position.lat+';'+dest.lng+','+dest.lat;
    text.textContent='جارٍ حساب الطريق…';
    try{
      const res=await fetch('https://router.project-osrm.org/route/v1/driving/'+coords+'?overview=full&geometries=geojson&steps=true',{signal:request.signal,credentials:'omit'});
      if(!res.ok)throw Error();
      const body=await res.json();if(body.code!=='Ok')throw Error();
      const next=guidanceRoute(body.routes[0]);
      if(!dialog.open||generation!==sequence)return;
      route=next;progress=0;line?.remove();line=L.polyline(next.points,{color:'#215fbb',weight:6}).addTo(map);
    }catch{
      if(generation===sequence&&dialog.open)text.textContent='تعذّر تحميل الطريق. هنحاول تاني تلقائيًا.';
    }finally{clearTimeout(timeout);if(controller===request){controller=null;if(route&&dialog.open)update();}}
  }
  function update(){
    if(!dialog.open)return;
    const o=order();if(!o){dialog.close();return}
    updateTarget(o);if(!dest)return;
    if(!position||Date.now()-fixAt>20000){text.textContent='محتاجين موقع الطيار الحالي. شغّل GPS واسمح لولعه بالموقع.';estimate.textContent='';return}
    if(!route){getRoute();return}
    const match=guidancePosition(route,position,progress);
    if(!match||match.gap>65){
      line?.remove();line=null;route=null;estimate.textContent='';text.textContent='خرجت عن المسار، جارٍ تحديث الطريق…';getRoute();return;
    }
    progress=Math.max(progress,match.meters);
    const remaining=Math.max(0,route.meters-progress);
    if(remaining<45&&position.distanceTo(dest)<45){text.textContent='وصلت بالقرب من '+title.textContent;estimate.textContent='';speak(stage+'arrive',text.textContent);return}
    const next=route.steps.find((s,i)=>i>0&&s.startsAt>progress+4)||route.steps.at(-1);
    text.textContent='بعد '+guidanceDistance(Math.max(0,next.startsAt-progress))+' · '+guidanceTurn(next);
    const distance=next.startsAt-progress;
    speak(stage+'|'+next.startsAt+'|'+(distance<=100?'near':'ahead'),text.textContent);
    estimate.textContent='متبقي '+guidanceDistance(remaining)+' · حوالي '+Math.max(1,Math.round(route.duration*remaining/route.meters/60))+' دقيقة';
  }
  try{
    await ensureLeaflet();if(!dialog.open)return;
    map=L.map(dialog.querySelector('.guidance-map')).setView(mapCenter,15);
    L.tileLayer('https://tile.openstreetmap.org/{z}/{x}/{y}.png',{maxZoom:19,attribution:'&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors'}).addTo(map);
    installDriverFollow(map);
    map.on('click',e=>{
      if(dest)return;
      candidate=e.latlng;endMarker?.remove();endMarker=L.circleMarker(candidate,{radius:9,color:'#fff',fillColor:'#e35a29',fillOpacity:1}).addTo(map);choose.hidden=false;
    });
    choose.onclick=()=>{if(candidate&&order()){dest=candidate;choose.hidden=true;updateGoogleLink(order());update()}};
    dialog.querySelector('[data-follow]').onclick=()=>{following=true;clearTimeout(map._driverResume);map._driverResume=null;if(position)followDriver(map,position,guidanceMotion?.course,true)};
    update();showTrip();following=true;
    const arrow=driverArrowIcon();let guidanceMotion=null;
    if(navigator.geolocation)watch=navigator.geolocation.watchPosition(fix=>{
      if(!dialog.open)return;
      if(fix.coords.accuracy>100){fixAt=0;update();return}
      if(guidanceMotion&&fix.timestamp<guidanceMotion.time)return;
      guidanceMotion=driverMotion(guidanceMotion,fix);
      fixAt=fix.timestamp;position=L.latLng(fix.coords.latitude,fix.coords.longitude);
      if(marker)marker.setLatLng(position);else marker=L.marker(position,{icon:arrow}).addTo(map);
      turnDriverArrow(marker,guidanceMotion.course);
      if(following)followDriver(map,position,guidanceMotion.course);update();
    },()=>{fixAt=0;update()},{enableHighAccuracy:true,maximumAge:3000,timeout:12000});
    timer=setInterval(update,1500);
  }catch{if(dialog.open)text.textContent='تعذّر فتح خريطة الملاحة. ارجع للطلب وحاول تاني.'}
}
