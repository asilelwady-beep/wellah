let featureConfig={email_otp_ready:false,sms_otp_ready:false,ai_ready:false,whatsapp:''},authChallenge='',authPurpose='register',adminPage=location.hash==='#products'?'admin-products':'admin-overview',lastSupportId=null;
function featureAPI(path,data){return window.runAppAction(path,data,()=>featureRequest(path,data))}
async function featureRequest(path,data){const {response:r,data:v}=await fetchJsonWithTimeout('/api/'+path,{method:'POST',headers:{'Content-Type':'application/json',...(token?{Authorization:'Bearer '+token}:{})},body:JSON.stringify(data)},20000);if(!r.ok)throw Error(v.error||'تعذر إتمام الطلب');return v}
async function loadFeatureConfig(){try{let r=await fetch('/api/auth-config');if(r.ok)featureConfig=await r.json()}catch{}paintSupport()}
function installCustomerLoginStyles(){if(document.getElementById('customer-login-styles'))return;const style=document.createElement('style');style.id='customer-login-styles';style.textContent=[
'body:has(.customer-login-shell){background:radial-gradient(ellipse at 12% 8%,#ffe8b4 0,transparent 34%),linear-gradient(145deg,#fff8ef,#fff0e2 55%,#fff9ef);min-height:100vh}',
'body:has(.customer-login-shell) main{max-width:1050px;padding:24px 18px 44px}',
'.customer-login-shell{max-width:850px;margin:0 auto;padding:10px 0 30px}',
'.customer-login-hero{position:relative;isolation:isolate;display:flex;align-items:center;justify-content:space-between;gap:18px;min-height:176px;padding:25px 30px;margin:0 0 18px;overflow:hidden;border-radius:28px;color:#fff;background:linear-gradient(118deg,#a92f12 0%,#dc4818 54%,#f17626 100%);box-shadow:0 18px 38px #ad401e29}',
'.customer-login-hero:before,.customer-login-hero:after{content:\"\";position:absolute;z-index:-1;border-radius:50%;background:#ffffff13}',
'.customer-login-hero:before{width:230px;height:230px;left:-55px;top:-105px}',
'.customer-login-hero:after{width:155px;height:155px;left:95px;bottom:-110px}',
'.customer-login-hero-copy{max-width:520px}.customer-login-hero h2{font-size:clamp(25px,5vw,37px);line-height:1.25;margin:10px 0 5px;color:#fff}.customer-login-hero p{margin:0;color:#ffead7;font-size:15px}',
'.customer-login-brand{display:flex;align-items:center;gap:12px;font-weight:800;font-size:18px;color:#ffe395}',
'.customer-login-logo{display:grid;place-items:center;width:54px;height:54px;border-radius:18px;background:linear-gradient(145deg,#ffe082,#ffb53b);color:#9d310e;box-shadow:0 7px 17px #69200f45}',
'.customer-login-logo svg{width:32px;height:32px;fill:currentColor}.customer-login-spark{font-size:76px;line-height:1;color:#ffda84;transform:rotate(-10deg);filter:drop-shadow(0 9px 12px #721b1640)}',
'.customer-login-shell .customer-preview-card{border:1px solid #f2d9bd;background:#fffaf4!important;border-radius:17px;color:#71452f;margin:0 0 16px;padding:13px 17px;text-align:right!important;box-shadow:0 5px 18px #84411b0b}.customer-login-shell .customer-preview-card h2{font-size:16px;margin:0 0 4px}.customer-login-shell .customer-preview-card p{margin:3px 0;font-size:13px}.customer-login-shell .customer-preview-card button{min-height:40px;padding:8px 13px;background:#fff0df;color:#9d3816;border:1px solid #f2d1b2}',
'.customer-login-forms{grid-template-columns:repeat(2,minmax(0,1fr));gap:15px;align-items:stretch}.customer-login-forms>.card{margin:0;padding:22px;border-radius:23px;border:1px solid #f0dfd1;box-shadow:0 12px 32px #783c1c0d;background:#fff}',
'.customer-login-card{border-top:4px solid #d84918!important}.customer-register-card{border-top:4px solid #f2bd4d!important}',
'.customer-login-title{display:flex;align-items:center;gap:12px;margin:0 0 18px}.customer-login-title h2{margin:0;color:#512d1f;font-size:22px}.customer-login-title p{margin:3px 0 0;color:#7c736c;font-size:13px}',
'.customer-login-icon{width:48px;height:48px;flex:none;display:grid;place-items:center;border-radius:15px;background:#fff0e3;color:#c44816}.customer-login-icon svg{width:25px;height:25px;fill:none;stroke:currentColor;stroke-width:2;stroke-linecap:round;stroke-linejoin:round}',
'.customer-login-shell label{color:#59483d;font-size:14px;margin:13px 0 6px}.customer-login-shell label.customer-login-label{display:flex;align-items:center;gap:7px}.customer-login-shell .field-icon{width:18px;height:18px;color:#c44816;display:inline-grid;place-items:center;font-size:16px}',
'.customer-login-shell input{border:1px solid #ead9cb;border-radius:13px;background:#fffdfa;min-height:48px;padding:11px 13px;color:#392c25}.customer-login-shell input:focus{outline:3px solid #ffd7b6;outline-offset:1px;border-color:#df5a23}',
'.customer-login-card>button:not(.secondary),.customer-register-card>button:not(.secondary){width:100%;min-height:50px;margin-top:17px;border-radius:14px;background:linear-gradient(105deg,#b93412,#e3531b);font-weight:800;font-size:16px;box-shadow:0 8px 18px #bd431c2b}',
'.customer-login-card>button.secondary,.customer-register-card>button.secondary{width:100%;margin-top:8px;border:1px solid #f0d6c0;background:#fff6ed;color:#a83b17;font-weight:700}',
'.customer-login-shell .password-visibility-wrap>input{padding-inline-end:51px!important}.customer-login-shell .password-visibility-toggle{width:38px;height:38px;border-radius:10px;color:#a94721!important;background:#fff0e3!important;font-size:17px;min-height:38px;min-width:38px;inset-inline-end:6px}',
'.customer-login-shell .muted{color:#7b716b}.customer-login-shell .customer-login-card>.muted{text-align:center;margin:13px 0 0;font-size:12px}',
'.customer-register-card .customer-login-title{margin-bottom:12px}.customer-register-card .muted{font-size:12px;line-height:1.65}',
'@media(max-width:680px){body:has(.customer-login-shell) main{padding:12px 14px 30px}.customer-login-shell{padding-top:4px}.customer-login-hero{min-height:148px;padding:20px;border-radius:23px;margin-bottom:14px}.customer-login-brand{font-size:15px}.customer-login-logo{width:47px;height:47px;border-radius:15px}.customer-login-spark{font-size:58px}.customer-login-hero p{font-size:13px}.customer-login-forms{grid-template-columns:1fr;gap:12px}.customer-login-forms>.card{padding:19px;border-radius:20px}.customer-login-title h2{font-size:20px}}'
].join('');document.head.appendChild(style)}
function installDriverLoginStyles(){if(document.getElementById('driver-login-styles'))return;const style=document.createElement('style');style.id='driver-login-styles';style.textContent=`
body:has(.driver-login-shell){background:radial-gradient(ellipse at 88% 8%,rgba(255,183,84,.28),transparent 34%),radial-gradient(ellipse at 6% 92%,rgba(207,48,31,.12),transparent 32%),linear-gradient(145deg,#fffaf6,#fff0e2 55%,#fff8f2);min-height:100vh}
body:has(.driver-login-shell) main{max-width:760px;padding:22px 18px 44px}
.driver-login-shell{max-width:650px;margin:0 auto;padding:8px 0 28px}
.driver-login-hero{display:flex;align-items:center;gap:17px;padding:24px 26px;margin-bottom:17px;border-radius:27px;background:linear-gradient(120deg,#a92f12 0%,#dc4818 56%,#f17626 100%);color:#fff;box-shadow:0 18px 42px rgba(173,64,30,.2);position:relative;overflow:hidden}
.driver-login-mark{display:grid;place-items:center;flex:0 0 64px;width:64px;height:64px;border-radius:21px;background:linear-gradient(145deg,#ffb542,#f26827);box-shadow:0 9px 22px rgba(0,0,0,.2)}
.driver-login-mark svg{width:40px;height:40px;fill:none;stroke:#fff;stroke-width:1.8;stroke-linecap:round;stroke-linejoin:round}
.driver-login-hero h2{margin:0 0 7px;color:#fff;font-size:23px}.driver-login-hero p{margin:0;color:#e9edf5;line-height:1.7}
.driver-login-card{padding:24px;border:1px solid #e5e8ef;border-radius:24px;background:#fff;box-shadow:0 14px 38px rgba(102,52,24,.09)}
.driver-login-title{display:flex;align-items:center;gap:12px;margin-bottom:19px}
.driver-login-title h3{margin:0;color:#512d1f;font-size:20px}.driver-login-title p{margin:4px 0 0;color:#7c736c;font-size:14px}
.driver-login-badge{display:grid;place-items:center;flex:0 0 46px;width:46px;height:46px;border-radius:15px;background:#fff1e5;color:#d94a25}
.driver-login-badge svg{width:24px;height:24px;fill:none;stroke:currentColor;stroke-width:1.8;stroke-linecap:round;stroke-linejoin:round}
.driver-login-card label{display:flex;align-items:center;gap:8px;margin:14px 0 7px;color:#59483d;font-weight:700}
.driver-login-card .driver-label-icon{color:#da512d;font-size:17px}
.driver-login-card input{width:100%;min-height:50px;padding:12px 14px;border:1px solid #ead9cb;border-radius:14px;background:#fffdfa;color:#392c25;font:inherit;outline:none;transition:border-color .18s,box-shadow .18s}
.driver-login-card input:focus{border-color:#e16537;box-shadow:0 0 0 4px rgba(225,101,55,.12)}
.driver-password-wrap{position:relative}.driver-password-wrap input{padding-left:52px}
.driver-password-toggle{position:absolute;left:8px;top:50%;transform:translateY(-50%);display:grid;place-items:center;width:38px;height:38px;padding:0;border:0;border-radius:11px;background:#fff0e3;color:#a83b17}
.driver-password-toggle svg{width:20px;height:20px;fill:none;stroke:currentColor;stroke-width:1.8;stroke-linecap:round;stroke-linejoin:round}
.driver-login-submit{width:100%;margin-top:20px;border:0!important;border-radius:14px!important;background:linear-gradient(110deg,#e84c25,#f28a32)!important;color:#fff!important;font-weight:800!important;box-shadow:0 9px 20px rgba(225,83,42,.2)}
.driver-forgot-link{display:block;width:100%;margin:11px 0 0;padding:10px;border:0;background:transparent;color:#b83e21;text-align:center;font-weight:700}
.driver-login-note{display:flex;align-items:flex-start;gap:9px;margin:17px 0 0;padding:12px 14px;border-radius:14px;background:#fff8f2;color:#74675f;font-size:13px;line-height:1.7}
.driver-login-note .driver-label-icon{color:#e17a2f;font-size:16px}
.driver-recovery-card{max-width:500px;margin:24px auto;padding:24px;border:1px solid #f0dfd1;border-radius:24px;background:white;box-shadow:0 14px 38px rgba(102,52,24,.09)}
.driver-recovery-card h2{margin-top:0;color:#512d1f}.driver-recovery-card .driver-recovery-icon{display:grid;place-items:center;width:52px;height:52px;margin-bottom:14px;border-radius:17px;background:#fff1e5;color:#d94a25;font-size:25px}
.driver-recovery-card button{width:100%;margin-top:12px}
.driver-login-hero{background:linear-gradient(115deg,#a83d1c,#d6622d);box-shadow:none;border-radius:21px}.driver-login-mark{background:#ffffff22;box-shadow:none}.driver-login-card{box-shadow:none;border-radius:20px}.driver-login-title h3{color:#263442}.driver-login-submit{background:#bf4b21!important;box-shadow:none!important}.driver-login-note{background:#f5f7f9;color:#6c7985}.driver-login-card input{background:#fafbfc;border-color:#dce2e8}.driver-login-card .driver-label-icon svg{width:18px;height:18px}.driver-login-card label{font-size:13px}.driver-login-hero p{font-size:13px}
@media(max-width:560px){body:has(.driver-login-shell) main{padding:13px 12px 30px}.driver-login-shell{padding-top:2px}.driver-login-hero{padding:20px 18px;border-radius:23px}.driver-login-mark{flex-basis:56px;width:56px;height:56px;border-radius:18px}.driver-login-hero h2{font-size:20px}.driver-login-card{padding:19px;border-radius:21px}}
`;document.head.appendChild(style)}
function toggleDriverPassword(){const input=$('login-pass'),button=$('driver-password-toggle');if(!input||!button)return;const visible=input.type==='password';input.type=visible?'text':'password';button.setAttribute('aria-label',visible?'إخفاء كلمة المرور':'إظهار كلمة المرور');button.innerHTML=visible?'<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M3 3l18 18"/><path d="M10.6 10.6a2 2 0 0 0 2.8 2.8"/><path d="M2 12s3.6-7 10-7 10 7 10 7"/></svg>':'<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M2 12s3.6-7 10-7 10 7 10 7-3.6 7-10 7S2 12 2 12Z"/><circle cx="12" cy="12" r="3"/></svg>'}
function driverForgotPassword(){installDriverLoginStyles();$('app').innerHTML=`<section class="driver-recovery-card"><span class="driver-recovery-icon" aria-hidden="true">🔐</span><h2>استرداد حساب الطيّار</h2><p>لأمان حسابك ومحفظتك، مسؤول ولعه هو اللي بيتحقق من هويتك ويعيد تعيين كلمة المرور.</p><p class="muted">تواصل مع المسؤول من قناة الدعم المعتادة، وبعد استلام كلمة المرور المؤقتة غيّرها من إعدادات حسابك.</p><button onclick="render()">رجوع لتسجيل الدخول</button></section>`;paintSupport()}
function loginView(){if(location.pathname.replace(/\/$/,'')==='/admin'){installAdminAuthStyles();return adminLoginView()}let html=loginViewLegacy();const customerLogin=location.pathname==='/'||location.pathname==='/customer'||expectedAppRole==='customer';if(customerLogin){installCustomerLoginStyles();html=html.replace('<div class="card" style="background:#ecf8ef;text-align:center">','<div class="card customer-preview-card" style="background:#ecf8ef;text-align:center">').replace('<div class="grid">','<div class="grid customer-login-forms">').replace('<div class="card"><h2>دخول ولعه</h2>','<div class="card customer-login-card"><div class="customer-login-title"><span class="customer-login-icon"><svg viewBox="0 0 24 24" aria-hidden="true"><path d="M20 21a8 8 0 0 0-16 0"/><circle cx="12" cy="8" r="4"/></svg></span><div><h2>تسجيل الدخول</h2><p>سجل دخولك واطلب اللي تحتاجه بسهولة.</p></div></div>').replace('<div class="card"><h2>حساب عميل جديد</h2>','<div class="card customer-register-card"><div class="customer-login-title"><span class="customer-login-icon"><svg viewBox="0 0 24 24" aria-hidden="true"><path d="M16 21v-2a4 4 0 0 0-4-4H7a4 4 0 0 0-4 4v2"/><circle cx="9.5" cy="7" r="4"/><path d="M19 8v6M16 11h6"/></svg></span><div><h2>حساب عميل جديد</h2><p>أنشئ حسابك وابدأ طلباتك.</p></div></div>').replace('<label>اسم المستخدم أو رقم الهاتف</label>','<label class="customer-login-label"><span class="field-icon" aria-hidden="true">☎</span>اسم المستخدم أو رقم الهاتف</label>').replace('<label>كلمة المرور</label>','<label class="customer-login-label"><span class="field-icon" aria-hidden="true">🔒</span>كلمة المرور</label>').replace('<label>الاسم</label>','<label class="customer-login-label"><span class="field-icon" aria-hidden="true">♙</span>الاسم</label>').replace('<label>رقم الهاتف (11 رقمًا)</label>','<label class="customer-login-label"><span class="field-icon" aria-hidden="true">☎</span>رقم الهاتف (11 رقمًا)</label>').replace('<label>كلمة مرور (10 أحرف على الأقل)</label>','<label class="customer-login-label"><span class="field-icon" aria-hidden="true">🔒</span>كلمة مرور (10 أحرف على الأقل)</label>');html='<div class="customer-login-shell"><section class="customer-login-hero"><div class="customer-login-hero-copy"><div class="customer-login-brand"><span class="customer-login-logo"><svg viewBox="0 0 32 32" aria-hidden="true"><path d="M18.6 2.5c.8 5-1.7 6.7-4.4 9.6-2.4 2.6-3.3 4.8-2.5 7.2.4-2.2 1.9-3.5 3.8-4.4-.2 3.7 3.1 4.2 2.8 7.6-.2 1.7-1.4 3-3.2 3.3 4.5.8 8.8-2.4 8.8-7.2 0-5.2-4.2-9.6-5.3-16.1ZM9.4 14.4C5.2 18.5 6 25.8 11.4 28c-2.2-2.6-1.8-4.7-.4-6.6-1.2-2.3-1.7-4.4-1.6-7Z"/></svg></span>ولّعه</div><h2>أهلاً بيك في ولّعه</h2><p>طلباتك ومشاويرك أسهل… كل اللي تحتاجه في مكان واحد.</p></div><span class="customer-login-spark" aria-hidden="true">✦</span></section>'+html+'</div>';}if(location.pathname.startsWith('/driver')||expectedAppRole==='driver'){installDriverLoginStyles();html=html.replace('<h2>دخول تطبيق الطيار</h2><p>حسابك الخاص في ولعه، مشاويرك ومحفظتك.</p>','<div class="driver-login-title"><span class="driver-login-badge"><svg viewBox="0 0 24 24" aria-hidden="true"><circle cx="5.5" cy="17.5" r="2.5"/><circle cx="18.5" cy="17.5" r="2.5"/><path d="M8 17.5h6l2.5-6H12l-2-3H7l2 3 2 3"/></svg></span><div><h3>تسجيل دخول الطيار</h3><p>سجّل دخولك لاستقبال الطلبات ومتابعة مستحقاتك.</p></div></div>').replace('<label>إيميل الطيار أو اسم المستخدم أو رقم الهاتف</label>','<label><span class="driver-label-icon" aria-hidden="true">'+driverIcon('phone')+'</span>إيميل الطيار أو اسم المستخدم أو رقم الهاتف</label>').replace('<label>كلمة المرور</label>','<label><span class="driver-label-icon" aria-hidden="true">'+driverIcon('shield')+'</span>كلمة المرور</label>').replace('<input id="login-pass" type="password" autocomplete="current-password">','<div class="driver-password-wrap"><input id="login-pass" type="password" autocomplete="current-password"><button id="driver-password-toggle" class="driver-password-toggle" type="button" aria-label="إظهار كلمة المرور" onclick="toggleDriverPassword()"><svg viewBox="0 0 24 24" aria-hidden="true"><path d="M2 12s3.6-7 10-7 10 7 10 7-3.6 7-10 7S2 12 2 12Z"/><circle cx="12" cy="12" r="3"/></svg></button></div>').replace('<button onclick="login()">دخول حسابي</button>','<button class="driver-login-submit" onclick="login()">دخول حسابي</button>').replace(/<button class="secondary" onclick="alert\('لو نسيت كلمة المرور[^"]*">نسيت كلمة المرور[^<]*<\/button>/,'<button class="driver-forgot-link" type="button" onclick="driverForgotPassword()">نسيت كلمة المرور؟</button>').replace('<p class="muted">المسؤول ينشئ حسابك باسمك من لوحة التحكم.</p>','<p class="driver-login-note"><span class="driver-label-icon" aria-hidden="true">'+driverIcon('shield')+'</span><span>المسؤول ينشئ حسابك من لوحة التحكم. لو نسيت كلمة المرور، اطلب إعادة تعيينها من مسؤول ولعه.</span></p>');html=html.replace('<div class="card" style="max-width:460px;margin:auto">','<div class="card driver-login-card">');html='<div class="driver-login-shell"><section class="driver-login-hero"><span class="driver-login-mark" aria-hidden="true"><svg viewBox="0 0 32 32"><circle cx="8" cy="23" r="3.5"/><circle cx="25" cy="23" r="3.5"/><path d="M11.5 23h8l3-8h-6l-3-4h-4l3 4 3 4"/><path d="M21 9h4l2 3"/></svg></span><div><h2>ابدأ يومك مع ولعه</h2><p>سجّل دخولك وتابع طلباتك ومشاويرك من مكان واحد.</p></div></section>'+html+'</div>';}html=html.replace('<button onclick="register()">','<label>تأكيد كلمة المرور</label><input id="reg-confirm" type="password" autocomplete="new-password"><label>إجابة استرداد الحساب</label><input id="reg-recovery" autocomplete="off" placeholder="اسم أو كلمة خاصة تختارها"><p class="muted">اختار إجابة سرية مش سهلة التخمين أو منشورة على حساباتك.</p>'+termsCheckbox('register-terms','customer')+'<button onclick="register()">');html=html.replace(/onclick="alert\('لو نسيت كلمة المرور[^\"]*"/,'onclick="forgotPassword()"');html=html.replace('<button onclick="login()">دخول</button>','<button onclick="login()">دخول</button><button class="secondary" onclick="forgotPassword()">نسيت كلمة المرور؟</button>');html=html.replace('<button onclick="login()">دخول لوحة التحكم</button>','<button onclick="login()">دخول لوحة التحكم</button><button class="secondary" onclick="forgotPassword()">نسيت كلمة المرور؟</button>');return html}
let registrationOtpTimer=0,lastRegistrationOtpNumber='';
function scheduleRegistrationOTP(){clearTimeout(registrationOtpTimer);authChallenge='';let input=$('reg-phone'),value=input.value,phone=localRegistrationPhone(registrationPhoneText(value));if(!phone)return;registrationOtpTimer=setTimeout(()=>{if($('reg-phone')?.value===value&&lastRegistrationOtpNumber!==phone)requestOTP('register')},700)}
async function requestOTP(purpose){const method=purpose==='register'?'phone':purpose==='link'?'email':$('reset-method').value,id=purpose==='register'?'reg-phone':purpose==='link'?'link-email':'reset-destination',destination=$(id).value.trim();let status=$('otp-status');authChallenge='';status.textContent='جارٍ إرسال الرمز…';try{let v=await featureAPI('auth/send-code',{[method]:destination,purpose});if($(id)?.value.trim()!==destination)return;authChallenge=v.challenge_id;authPurpose=purpose;if(purpose==='register')lastRegistrationOtpNumber=localRegistrationPhone(registrationPhoneText(destination));status.textContent=v.message}catch(e){status.textContent=e.message}}
function clearRegisterError(){document.querySelectorAll('.register-input-error').forEach(input=>{input.classList.remove('register-input-error');input.removeAttribute('aria-invalid')});document.querySelectorAll('.register-form-error,.register-inline-error').forEach(note=>note.remove())}
function registrationPhoneText(value){
  const text=String(value).replace(/[٠-٩]/g,c=>String(c.charCodeAt(0)-0x660))
    .replace(/[۰-۹]/g,c=>String(c.charCodeAt(0)-0x6f0)).trim();
  return (text.startsWith('+')?'+':'')+text.replace(/[^0-9]/g,'');
}
function localRegistrationPhone(value){
  const match=/^(?:(?:\+20|0020|20)0?|0)(1[0125][0-9]{8})$/.exec(value);
  return match?'0'+match[1]:'';
}
function normalizeRegistrationPhoneInput(input){
  const text=registrationPhoneText(input.value);
  if(input.value===text)return;
  const cursor=registrationPhoneText(input.value.slice(0,input.selectionStart)).length;
  input.value=text;
  input.setSelectionRange(cursor,cursor);
}
function showRegisterError(error){clearRegisterError();const raw=String(error?.message||''),lower=raw.toLowerCase();let field='',message='';
if((lower.includes('unique constraint')&&lower.includes('users.phone'))||(/phone|هاتف/.test(lower)&&/(already|exists|unique|مستخدم|مسجل|مسجّل)/.test(lower))){field='reg-phone';message='رقم الهاتف مسجّل بالفعل. سجّل الدخول أو استخدم رقمًا آخر.'}
else if(lower.includes('11 رقمًا')){field='reg-phone';message='اكتب رقم موبايل مصري من 11 رقمًا. تقدر تضيف مفتاح مصر +20 في الأول.'}
else if(/confirm|match|تأكيد|متطابق/.test(lower)){field='reg-confirm';message='كلمتا المرور غير متطابقتين.'}
else if(/password|كلمة المرور/.test(lower)){field='reg-pass';message='راجع كلمة المرور؛ يجب أن تكون 10 أحرف على الأقل.'}
else if(/phone|هاتف/.test(lower)){field='reg-phone';message='راجع رقم الهاتف وأدخله بصيغة صحيحة.'}
else if(/name|اسم/.test(lower)){field='reg-name';message='اكتب الاسم قبل إنشاء الحساب.'}
else if(/recovery|استرداد|إجابة/.test(lower)){field='reg-recovery';message='اكتب إجابة استرداد من 3 إلى 120 حرفًا.'}
if(field){const input=$(field);if(input){input.classList.add('register-input-error');input.setAttribute('aria-invalid','true');const note=document.createElement('div');note.className='register-inline-error';note.setAttribute('role','alert');note.textContent=message;(input.closest('.password-visibility-wrap')||input).insertAdjacentElement('afterend',note);input.addEventListener('input',()=>{input.classList.remove('register-input-error');input.removeAttribute('aria-invalid');if(note.isConnected)note.remove()},{once:true});input.focus();return}}
const first=$('reg-name');if(first){const note=document.createElement('div');note.className='register-form-error';note.setAttribute('role','alert');note.textContent='تعذر إنشاء الحساب. راجع البيانات وحاول مرة أخرى.';first.insertAdjacentElement('beforebegin',note);first.focus()}}
function installRegisterErrorStyles(){if(document.getElementById('register-error-styles'))return;const style=document.createElement('style');style.id='register-error-styles';style.textContent='.register-input-error{border-color:#c62828!important;box-shadow:0 0 0 3px #c6282820!important}.register-inline-error,.register-form-error{color:#b42318;font-size:14px;font-weight:700;margin:7px 3px 0;display:flex;align-items:center;gap:6px}.register-inline-error:before,.register-form-error:before{content:"⚠";font-size:16px}.register-form-error{padding:10px 12px;border-radius:12px;background:#fff0ee;margin:0 0 12px}';document.head.appendChild(style)}
async function register(){
  installRegisterErrorStyles();
  clearRegisterError();
  const phone=localRegistrationPhone(registrationPhoneText($('reg-phone').value));
  const name=$('reg-name').value.trim();
  const password=$('reg-pass').value;
  const confirmation=$('reg-confirm').value;
  try{
    if(!name)throw new Error('اكتب الاسم قبل إنشاء الحساب');
    if(!phone)throw new Error('اكتب رقم موبايل مصري صحيح من 11 رقمًا');
    if(Array.from(password).length<10)throw new Error('كلمة المرور لازم تكون 10 أحرف على الأقل');
    if(password!==confirmation)throw new Error('كلمتا المرور غير متطابقتين');
    const agreement=$('register-terms');
    if(!agreement.checked){agreement.focus();return alert('لازم توافق على الشروط والأحكام قبل إنشاء الحساب')}
    await featureAPI('register',{name,phone,password,confirm_password:confirmation,recovery_answer:$('reg-recovery').value,terms_version:termsVersion()});
    alert('تم إنشاء حسابك. سجّل الدخول برقم الهاتف وكلمة المرور.');
    render();
  }catch(e){showRegisterError(e)}
}
function forgotPassword(){installRegisterErrorStyles();authChallenge='';authPurpose='recovery';$('app').innerHTML=`<section class="card" style="max-width:480px;margin:auto"><h2>استرداد الحساب</h2><p>اكتب رقم الهاتف وإجابة الاسترداد التي سجلتها عند إنشاء الحساب.</p><label>رقم الهاتف</label><input id="reset-phone" type="tel" inputmode="tel" autocomplete="username" placeholder="رقم الموبايل المسجل"><label>إجابة الاسترداد</label><input id="reset-answer" autocomplete="off" placeholder="الإجابة السرية"><p class="muted">اختار إجابة مش واضحة للناس أو منشورة على حساباتك.</p><label>كلمة المرور الجديدة (10 أحرف على الأقل)</label><input id="reset-pass" type="password" autocomplete="new-password"><label>أعد كتابة كلمة المرور</label><input id="reset-confirm" type="password" autocomplete="new-password"><button onclick="resetForgottenPassword()">حفظ كلمة المرور</button><p id="recovery-status" role="status"></p><button class="secondary" onclick="render()">رجوع لتسجيل الدخول</button></section>`;paintSupport()}
async function resetForgottenPassword(){let status=$('recovery-status');status.textContent='جارٍ التحقق…';document.querySelectorAll('.register-input-error').forEach(input=>{input.classList.remove('register-input-error');input.removeAttribute('aria-invalid');if(input.nextElementSibling?.classList.contains('register-inline-error'))input.nextElementSibling.remove()});try{await featureAPI('auth/recover',{phone:$('reset-phone').value,recovery_answer:$('reset-answer').value,password:$('reset-pass').value,confirm_password:$('reset-confirm').value});authChallenge='';alert('اتغيرت كلمة المرور. سجل الدخول برقم الهاتف وكلمة المرور الجديدة.');render()}catch(e){status.textContent=e.message;const message=String(e.message||'');const input=message.includes('11 رقمًا')||message.includes('موبايل مصري صحيح')?$('reset-phone'):message.includes('الإجابة')?$('reset-answer'):null;if(input){input.classList.add('register-input-error');input.setAttribute('aria-invalid','true');const note=document.createElement('div');note.className='register-inline-error';note.setAttribute('role','alert');note.textContent=message.includes('11 رقمًا')||message.includes('موبايل مصري صحيح')?'أدخل رقم الموبايل المصري كاملًا: 11 رقمًا.':'راجع إجابة الاسترداد التي اخترتها عند التسجيل.';input.insertAdjacentElement('afterend',note);input.addEventListener('input',()=>{input.classList.remove('register-input-error');input.removeAttribute('aria-invalid');if(note.isConnected)note.remove()},{once:true});input.focus()}}}
let selectedDriverId=null,driverTripDate='';
function cairoTripDate(value){if(!value)return '';let date=new Date(value);if(Number.isNaN(date.getTime()))return String(value).slice(0,10);let parts=new Intl.DateTimeFormat('en-GB',{timeZone:'Africa/Cairo',year:'numeric',month:'2-digit',day:'2-digit'}).formatToParts(date);let part=k=>parts.find(x=>x.type===k)?.value||'';return `${part('year')}-${part('month')}-${part('day')}`}
function openDriverTrips(id){selectedDriverId=id;driverTripDate='';render();document.querySelector('#driver-trip-search')?.scrollIntoView({behavior:'smooth',block:'start'})}
function showAllDriverTrips(){selectedDriverId=null;driverTripDate='';render()}
function clearDriverTripDate(){driverTripDate='';render()}
function closeDriverDialog(id){document.getElementById(id)?.remove()}
function openDriverTrip(id){const order=state.orders.find(o=>o.id===id&&o.driver_id===selectedDriverId);if(!order)return;closeDriverDialog('driver-trip-dialog');let dialog=document.createElement('dialog');dialog.id='driver-trip-dialog';dialog.className='admin-trip-dialog';dialog.innerHTML=`<div class="admin-trip-dialog-head"><strong>تفاصيل الطلب #${displayOrderNumber(order)} · ${esc(order.customer)}</strong><button class="secondary" onclick="closeDriverDialog('driver-trip-dialog')">إغلاق ✕</button></div><div class="admin-trip-dialog-body"><button class="driver-chat-open" onclick="openDriverChat(${order.id})">💬 عرض رسائل العميل والطيار · ${Number(state.chat_counts?.[String(order.id)]||0)} رسالة</button>${tripDetails(order,'admin')}</div>`;document.body.append(dialog);dialog.addEventListener('close',()=>dialog.remove());dialog.showModal()}
let driverChatRequest=0;
async function loadDriverChat(id,after=0){let dialog=document.getElementById('driver-chat-dialog'),stream=dialog?.querySelector('#driver-chat-stream'),statusEl=dialog?.querySelector('#driver-chat-status'),more=dialog?.querySelector('#driver-chat-more'),request=++driverChatRequest;if(!dialog||!stream)return;statusEl.textContent='جارٍ تحميل الرسائل…';more.hidden=true;try{const result=await featureAPI('admin/chat/archive',{order_id:id,after_id:after});if(request!==driverChatRequest||!dialog.isConnected)return;const messages=result.messages||[];if(!after)stream.innerHTML='';stream.insertAdjacentHTML('beforeend',messages.map(m=>`<article class="admin-message ${m.sender_role==='driver'?'from-driver':'from-customer'}"><span class="chat-author">${m.sender_role==='driver'?'🛵 الطيار':'👤 العميل'} · ${esc(m.sender_name)}</span><p>${esc(m.body)}</p><time datetime="${esc(m.at)}">${esc(new Date(m.at).toLocaleString('ar-EG',{timeZone:'Africa/Cairo',dateStyle:'short',timeStyle:'short'}))}</time></article>`).join(''));if(!stream.children.length)stream.innerHTML='<p class="muted">لا توجد رسائل محفوظة لهذا المشوار حتى الآن.</p>';statusEl.textContent=`${stream.querySelectorAll('.admin-message').length} رسالة معروضة`;more.hidden=!result.has_more;more.onclick=()=>loadDriverChat(id,result.next_id)}catch(e){if(request===driverChatRequest&&dialog.isConnected)statusEl.textContent='تعذر تحميل المحادثة: '+e.message}}
function openDriverChat(id){const order=state.orders.find(o=>o.id===id);if(!order)return;closeDriverDialog('driver-chat-dialog');let dialog=document.createElement('dialog');dialog.id='driver-chat-dialog';dialog.className='admin-trip-dialog admin-chat-dialog';dialog.innerHTML=`<div class="admin-trip-dialog-head"><strong>💬 رسائل الطلب #${displayOrderNumber(order)}</strong><button class="secondary" onclick="closeDriverDialog('driver-chat-dialog')">إغلاق ✕</button></div><div class="admin-trip-dialog-body"><p>بين ${esc(order.customer)} والطيار ${esc(order.driver_name||'السابق')}</p><div class="chat-participants"><span>👤 ${esc(order.customer)}</span><span>🛵 ${esc(order.driver_name||'الطيار')}</span></div><div id="driver-chat-stream" class="admin-chat-stream" role="log" aria-label="محادثة العميل والطيار"></div><p id="driver-chat-status" role="status"></p><button id="driver-chat-more" hidden>عرض رسائل إضافية</button><button class="secondary" onclick="loadDriverChat(${id})">تحديث الرسائل</button></div>`;document.body.append(dialog);dialog.addEventListener('close',()=>dialog.remove());dialog.showModal();loadDriverChat(id)}
function driverDirectory(){let driver=state.drivers.find(d=>d.id===selectedDriverId),orders=driver?state.orders.filter(o=>o.driver_id===driver.id):[],visible=driverTripDate?orders.filter(o=>cairoTripDate(o.created_at)===driverTripDate):orders;return driver?`<section class="card" id="driver-trip-search"><div class="section-heading"><h2>مشاوير ${esc(driver.name)}</h2><button class="secondary" onclick="showAllDriverTrips()">→ كل الطيارين</button></div><div class="driver-trip-filter"><label>تاريخ المشوار · بتوقيت مصر<input type="date" value="${esc(driverTripDate)}" onchange="driverTripDate=this.value;render()"></label><button class="secondary" onclick="clearDriverTripDate()">كل الأيام</button></div><p>${visible.length} طلب${driverTripDate?' يوم '+esc(driverTripDate):''}</p><div class="driver-order-cards">${visible.map(o=>`<article class="driver-order-card"><button class="driver-order-main" onclick="openDriverTrip(${o.id})"><span class="driver-order-top"><strong>طلب #${displayOrderNumber(o)}</strong><span class="tag">${esc(orderStatusLabel(o))}</span></span><span class="driver-order-title">${esc(o.customer)} · ${esc(o.kind==='ride'?'مشوار':o.kind==='products'?'طلب منتجات':'توصيل')}</span><span class="driver-order-meta">${esc(cairoTripDate(o.created_at))} · ${esc(o.area||'')} · ${money(o.total)}</span><span class="driver-order-link">عرض تفاصيل الطلب ←</span></button><button class="driver-order-chat" onclick="openDriverChat(${o.id})">💬 الرسائل (${Number(state.chat_counts?.[String(o.id)]||0)})</button></article>`).join('')||'<p class="muted">لا توجد طلبات للطيار في اليوم المحدد.</p>'}</div></section>`:`<section class="card"><h2>الطيارون المسجلون</h2><p>اختار طيارًا لعرض طلباته حسب التاريخ.</p><div class="driver-tiles">${state.drivers.map(d=>`<div class="driver-tile"><button class="driver-tile-open" onclick="openDriverTrips(${d.id})"><span class="driver-directory-avatar"><span class="driver-directory-initial" aria-hidden="true">${esc((d.name||"ط").trim().charAt(0)||"ط")}</span>${d.photo?`<img src="${esc(d.photo)}" alt="صورة ${esc(d.name)}" loading="lazy" decoding="async" onerror="this.remove()">`:""}</span><strong>${esc(d.name)}</strong><span>${esc(d.area)} · ${state.orders.filter(o=>o.driver_id===d.id).length} طلب · ${d.disabled?'حساب موقوف':d.available?'متاح':'غير متاح'}</span></button><details><summary>إدارة الطيار</summary><p>${esc(d.username||d.phone)} · ${esc(d.email||'بدون إيميل')}</p><div class="row">${d.disabled?`<button onclick="restoreDriver(${d.id})">استرجاع الطيار</button>`:`<button onclick="editDriver(${d.id})">تعديل الطيار</button><button class="secondary" onclick="deleteDriver(${d.id})">حذف الطيار</button><button onclick="driverAvailable(${d.id},${!d.available})">${d.available?'إيقاف التوافر':'تشغيل التوافر'}</button><button onclick="resetDriverPassword(${d.id})">إعادة تعيين كلمة المرور</button>`}</div></details></div>`).join('')||'<p>لم تضف طيارين بعد.</p>'}</div></section>`}
function editDriver(id){let d=state.drivers.find(x=>x.id===id);if(!d)return;let root=$('driver-editor');if(!root){root=document.createElement('div');root.id='driver-editor';$('admin-workspace').prepend(root)}root.innerHTML=`<section class="card"><h3>تعديل الطيار</h3><label>صورة الطيار التي تظهر للعميل<input id="edit-driver-photo" type="file" accept="image/*"></label><label>الاسم بالعربي أو الإنجليزي</label><input id="edit-driver-name" value="${esc(d.name)}"><label>اسم المستخدم</label><input id="edit-driver-username" value="${esc(d.username)}"><label>رقم الهاتف</label><input id="edit-driver-phone" value="${esc(d.phone)}"><label>إيميل الطيار</label><input id="edit-driver-email" type="email" value="${esc(d.email||'')}"><label>المنطقة</label><select id="edit-driver-area">${options(state.areas,d.area)}</select><button onclick="saveDriverEdit(${id})">حفظ التعديل</button><button class="secondary" onclick="$('driver-editor').remove()">إلغاء</button></section>`;root.scrollIntoView({block:'start'})}
async function saveDriverEdit(id){
  try{
    const data={id,name:$('edit-driver-name').value,username:$('edit-driver-username').value,phone:$('edit-driver-phone').value,email:$('edit-driver-email').value,area:$('edit-driver-area').value};
    const file=$('edit-driver-photo').files[0];
    if(file)data.photo=await compressDriverPhoto(file);
    await api('driver/update',data);
  }catch(e){alert(e.message)}
}
async function deleteDriver(id){if(!await window.appConfirm('حذف حساب الطيار من التشغيل؟ سيبقى سجل الطلبات والمحفظة ويمكن استرجاع الحساب.'))return;try{await api('driver/delete',{id})}catch(e){alert(e.message)}}
async function restoreDriver(id){try{await api('driver/restore',{id})}catch(e){alert(e.message)}}
let ratingPointerId=null;
function setRatingStars(id,value){const stars=Math.max(1,Math.min(5,Math.round(Number(value)||1))),control=document.querySelector('[data-rating-slider="'+id+'"]');if(!control)return;control.dataset.value=stars;control.setAttribute('aria-valuenow',stars);control.querySelectorAll('[data-rating-star]').forEach(star=>star.classList.toggle('is-selected',Number(star.dataset.ratingStar)<=stars));const input=$('rating-stars-'+id);if(input)input.value=stars;const label=$('rating-value-'+id);if(label)label.textContent=stars===1?'نجمة واحدة':stars===2?'نجمتان':stars+' نجوم'}
function ratingSliderAt(event,id){const control=document.querySelector('[data-rating-slider="'+id+'"]');if(!control)return;const hit=document.elementFromPoint(event.clientX,event.clientY)?.closest('[data-rating-star]');if(hit&&control.contains(hit)){setRatingStars(id,hit.dataset.ratingStar);return}const rect=control.getBoundingClientRect(),fromRight=Math.max(0,Math.min(rect.width,rect.right-event.clientX)),value=Math.max(1,Math.min(5,Math.floor(fromRight/rect.width*5)+1));setRatingStars(id,value)}
function ratingSliderStart(event,id){if(event.button!==undefined&&event.button!==0)return;event.preventDefault();ratingPointerId=event.pointerId;event.currentTarget.setPointerCapture?.(event.pointerId);ratingSliderAt(event,id)}
function ratingSliderMove(event,id){if(ratingPointerId!==event.pointerId)return;ratingSliderAt(event,id)}
function ratingSliderEnd(event,id){if(ratingPointerId!==event.pointerId)return;ratingSliderAt(event,id);ratingPointerId=null}
function ratingSliderKey(event,id){const control=event.currentTarget,current=Number(control.dataset.value||0);let next=current;if(event.key==='ArrowLeft')next=Math.min(5,current+1);else if(event.key==='ArrowRight')next=Math.max(1,current-1);else if(event.key==='Home')next=1;else if(event.key==='End')next=5;else return;event.preventDefault();setRatingStars(id,next)}
function ratingPanel(o){if(!state||!['customer','driver'].includes(tab)||o.status!=='delivered'||!o.driver_id)return '';let mine=(state.ratings||[]).find(r=>r.order_id===o.id&&r.sender_id===state.user.id),selected=Number(mine?.stars||0);return `<section class="card rating-card"><h3>تقييم ${tab==='customer'?'الطيار':'العميل'}</h3><p class="muted">اسحب على النجوم لاختيار تقييمك من ١ إلى ٥</p><div class="rating-star-slider" role="slider" tabindex="0" aria-label="اسحب لاختيار عدد النجوم" aria-valuemin="1" aria-valuemax="5" aria-valuenow="${selected}" data-rating-slider="${o.id}" data-value="${selected}" onpointerdown="ratingSliderStart(event,${o.id})" onpointermove="ratingSliderMove(event,${o.id})" onpointerup="ratingSliderEnd(event,${o.id})" onpointercancel="ratingSliderEnd(event,${o.id})" onkeydown="ratingSliderKey(event,${o.id})">${[1,2,3,4,5].map(stars=>`<span class="rating-star ${stars<=selected?'is-selected':''}" data-rating-star="${stars}" aria-hidden="true">★</span>`).join('')}</div><input type="hidden" id="rating-stars-${o.id}" value="${selected}"><p class="rating-value" id="rating-value-${o.id}" aria-live="polite">${selected?(selected===1?'نجمة واحدة':selected===2?'نجمتان':selected+' نجوم'):'لم يتم اختيار تقييم'}</p><label>تعليق اختياري<textarea id="rating-comment-${o.id}" maxlength="500">${esc(mine?.comment||'')}</textarea></label><button onclick="saveRating(${o.id})">${mine?'تحديث التقييم':'إرسال التقييم'}</button>${tab==='customer'?complaintPanel(o):''}</section>`}
function complaintPanel(o){return `<details><summary>عندك شكوى من الطيار؟</summary><p>الشكوى تروح للإدارة للمراجعة، وهي منفصلة عن النجوم.</p><label>نوع الشكوى<select id="complaint-category-${o.id}"><option>تأخير</option><option>أسلوب التعامل</option><option>مشكلة في الطلب</option><option>مشكلة في القيادة</option><option>أخرى</option></select></label><label>تفاصيل اختيارية<textarea id="complaint-details-${o.id}" maxlength="1000"></textarea></label><button onclick="sendDriverComplaint(${o.id})">إرسال الشكوى</button></details>`}
async function sendDriverComplaint(id){if(!await window.appConfirm('إرسال الشكوى للإدارة للمراجعة؟',{title:'إرسال الشكوى',confirmText:'إرسال الشكوى'}))return;try{await featureAPI('driver/complaint',{order_id:id,category:$('complaint-category-'+id).value,details:$('complaint-details-'+id).value});alert('وصلت الشكوى للإدارة')}catch(e){alert(e.message)}}
async function saveRating(id){try{const stars=Number($('rating-stars-'+id)?.value||0);if(!stars)throw Error('اسحب على النجوم واختار تقييمك الأول');await api('rating',{order_id:id,stars,comment:$('rating-comment-'+id).value})}catch(e){alert(e.message)}}
function adminRatings(){const ratings=state.ratings||[],complaints=state.driver_complaints||[];return `<div class="admin-review-columns"><section class="card"><div class="admin-list-heading"><h3>تقييمات العملاء والطيارين</h3><span>${ratings.length} تقييم</span></div><div class="admin-feedback-list">${ratings.map(r=>`<article class="admin-feedback-card"><div class="admin-record-head"><span class="admin-section-symbol">${adminIcon('star')}</span><div><strong>${esc(r.sender_name)}</strong><p>قيّم ${esc(r.target_name)} · طلب #${esc(r.order_id)}</p></div><b class="admin-stars">${esc(r.stars)} / 5</b></div><p class="admin-feedback-message">${esc(r.comment||'بدون تعليق مكتوب')}</p></article>`).join('')||adminEmptyPanel('star','لا توجد تقييمات حتى الآن','تظهر تقييمات العملاء والطيارين بعد تسليم الطلبات.')}</div></section><section class="card"><div class="admin-list-heading"><h3>شكاوى الطيارين</h3><span>${complaints.length} شكوى</span></div>${complaints.map(c=>`<article class="admin-feedback-card"><div class="admin-record-head"><strong>${esc(c.customer_name)}</strong><span class="admin-state-badge warning">${esc(c.category)}</span></div><p>الطيار: ${esc(c.driver_name)} · طلب #${esc(c.order_id)}</p><p class="admin-feedback-message">${esc(c.details||'لم تُضف تفاصيل')}</p></article>`).join('')||adminEmptyPanel('support','لا توجد شكاوى','تظهر هنا الشكاوى المسجلة من العملاء.')}</section></div>`}
function adminSupport(){const tickets=state.support_tickets||[];return `<div class="admin-service-health"><span class="admin-state-badge ${state.ai_ready?'positive':'neutral'}">${adminIcon('spark')} المساعد الآلي: ${state.ai_ready?'متصل':'غير مربوط'}</span><span class="admin-state-badge ${state.sms_otp_ready?'positive':'neutral'}">${adminIcon('bell')} رسائل التحقق: ${state.sms_otp_ready?'متصلة':'غير مربوطة'}</span></div><div class="admin-support-grid">${tickets.map(t=>`<article class="card admin-ticket"><div class="admin-record-head"><span class="admin-section-symbol">${adminIcon('support')}</span><div><strong>${esc(t.name)}</strong><p>تذكرة دعم #${esc(t.id)}</p></div><span class="admin-state-badge ${t.status==='open'?'warning':'positive'}">${t.status==='open'?'تحتاج مراجعة':'تم الرد'}</span></div><div class="admin-ticket-message"><small>رسالة العميل أو الطيار</small><p>${esc(t.message)}</p></div>${t.answer?`<div class="admin-ticket-answer"><small>${t.ai?'رد المساعد الآلي':'رد الدعم'}</small><p>${esc(t.answer)}</p></div>`:''}<label for="support-reply-${t.id}">رد المسؤول</label><textarea id="support-reply-${t.id}" maxlength="2000" placeholder="اكتب ردك هنا…"></textarea><div class="admin-form-actions"><button onclick="replySupport(${t.id})">${adminIcon('arrow')} إرسال الرد</button></div></article>`).join('')||adminEmptyPanel('support','لا توجد رسائل دعم','عند وصول رسالة جديدة ستظهر هنا لمراجعتها والرد عليها.')}</div>`}
async function replySupport(id){try{await api('support/reply',{id,answer:$('support-reply-'+id).value})}catch(e){alert(e.message)}}
function adminMerchantCreatePanel(){
  return `<section class="card merchant-create-panel" aria-labelledby="merchant-create-title">
    <div class="admin-subheading"><span class="admin-section-symbol">${adminIcon('store')}</span><h3 id="merchant-create-title">إضافة محل جديد</h3></div>
    <fieldset class="merchant-form-group">
      <legend>بيانات المحل</legend>
      <div class="admin-form-grid">
        <label>اسم المحل<input id="m-name" placeholder="مثال: ماركت ولعه"></label>
        <label>نوع المحل<select id="m-category">${options(state.categories.filter(c=>c.active).map(c=>c.name))}</select></label>
        <label>المنطقة<select id="m-area">${options(state.areas)}</select></label>
        <label>العنوان بالتفصيل<input id="m-address" placeholder="الشارع، أقرب علامة مميزة"></label>
      </div>
    </fieldset>
    ${merchantHoursFields('m')}
    <fieldset class="merchant-form-group">
      <legend>حساب دخول تطبيق المتاجر</legend>
      <p class="muted">اختياري. اكتب اسم المستخدم وكلمة مرور من ١٠ أحرف على الأقل لإنشاء الحساب مع المحل.</p>
      <div class="admin-form-grid">
        <label>اسم المستخدم<input id="m-store-username" autocomplete="off" maxlength="30" dir="ltr"></label>
        <label>كلمة المرور<input id="m-store-password" type="password" autocomplete="new-password" minlength="10" maxlength="128"></label>
      </div>
    </fieldset>
    <div class="admin-map-frame">
      <div class="admin-map-caption">${adminIcon('map')} موقع استلام المنتجات</div>
      <div id="merchant-map" class="map"></div>
      <p id="merchant-point" class="map-legend" role="status" aria-live="polite">حرّك الخريطة ثم اضغط على موقع المحل أو اختر منتصف الخريطة.</p>
      <button type="button" id="merchant-gps" onclick="locateMerchantGPS()">${adminIcon('map')} تحديد موقع المحل بالـGPS</button>
      <button type="button" class="merchant-center-select" onclick="chooseMerchantMapCenter()">${adminIcon('map')} اختيار منتصف الخريطة كموقع المحل</button>
    </div>
    <div class="merchant-photo-field" style="display:flex;gap:14px;align-items:center;flex-wrap:wrap;margin:16px 0;padding:16px;border:2px dashed #e49a62;border-radius:16px;background:#fff8f1"><span aria-hidden="true" style="font-size:32px">🖼️</span><div style="flex:1;min-width:220px"><strong style="display:block;font-size:16px;color:#7c3517">صورة أو لوجو المحل</strong><small style="display:block;margin:4px 0 10px;color:#687487">اختياري — أضف صورة واضحة لتظهر للعملاء بجانب اسم المحل.</small><label style="display:block;font-weight:700">اختيار صورة من الجهاز<input id="m-photo" type="file" accept="image/png,image/jpeg,image/webp" aria-label="اختيار صورة أو لوجو المحل" onchange="previewMerchantPhoto(this)" style="display:block;max-width:100%;margin-top:7px"></label><small style="display:block;margin-top:5px;color:#687487">الصورة تُصغّر تلقائيًا قبل الحفظ.</small></div><img id="m-photo-preview" alt="معاينة صورة المحل" hidden style="width:96px;height:96px;object-fit:contain;background:#fff;border:1px solid #e5eaf0;border-radius:14px;padding:5px"></div>
    <div class="admin-form-actions"><button type="button" onclick="createMerchant()">${adminIcon('store')} حفظ المحل</button></div>
  </section>
  <details class="card merchant-warehouse-settings">
    <summary>إعداد مخزن ولعه</summary>
    <p class="muted">استخدم المنطقة والعنوان ونقطة الاستلام من النموذج أعلاه لربط المنتجات بالمخزن. ${state.settings.warehouse_address?'مكان الاستلام الحالي: '+esc(state.settings.warehouse_address):'حدد مكان الاستلام قبل نشر أول منتج.'}</p>
    <button type="button" class="secondary" onclick="setupWarehouse()">تثبيت المخزن وربط المنتجات</button>
  </details>`;
}

function transportFeesPage(){
  const saved=state.settings.extra_pickup_fee_cents;
  return `<section class="card" id="admin-transport-fees">
    <label for="extra-pickup-fee">المبلغ بالجنيه لكل محل إضافي</label>
    <input id="extra-pickup-fee" type="number" min="0" max="100000" step="0.01" placeholder="٥"
      value="${saved==null?'':esc(Number(saved)/100)}" required>
    <button type="button" onclick="saveTransportFee()">حفظ</button>
  </section>`;
}
async function saveTransportFee(){
  const input=$('extra-pickup-fee');
  if(!input.reportValidity())return;
  try{
    await api('extra-pickup-fee',{amount:input.value});
    appNotify('تم حفظ رسوم التنقلات',{tone:'success'});
  }catch(error){appNotify(error.message,{tone:'error'})}
}
function parcelRateCard(){
  const s=state.settings;
  return `<div class="card" id="admin-parcel-rate">
    <h3>تسعير توصيل الأغراض</h3>
    <p class="muted">للشحنات بين المرسل والمستلم فقط. يثبت السعر بعد تأكيد الطلب.</p>
    <form onsubmit="event.preventDefault();saveParcelRate()">
      <label for="parcel-km">المسافة المشمولة في سعر البداية (كم)</label>
      <input required id="parcel-km" type="number" min="0.001" max="10000" step="0.001" value="${esc(s.parcel_base_km||'3')}">
      <label for="parcel-fee">سعر البداية (جنيه)</label>
      <input required id="parcel-fee" type="number" min="0" max="100000" step="0.01" value="${esc(s.parcel_base_fee||'')}">
      <label for="parcel-extra">سعر كل كيلومتر إضافي أو جزء منه (جنيه)</label>
      <input required id="parcel-extra" type="number" min="0" max="100000" step="0.01" value="${esc(s.parcel_extra_rate||'')}">
      <label for="s-return-percent">رسوم إرجاع الأغراض للمرسل (% من الشحن الأصلي)</label><input id="s-return-percent" type="number" step="0.01" min="0" max="100" value="${esc(state.settings.return_percent??50)}">
      <button type="submit">حفظ تسعير توصيل الأغراض</button>
    </form>
  </div>`;
}
async function saveParcelRate(){
  try{
    await api('parcel-rate',{base_km:$('parcel-km').value,base_fee:$('parcel-fee').value,
      extra_rate:$('parcel-extra').value,return_percent:$('s-return-percent').value});
    alert('تم حفظ تسعير توصيل الأغراض');
  }catch(e){alert(e.message)}
}
function adminSectionHTML(id){switch(id){case 'admin-transport-fees':return transportFeesPage();case 'admin-drivers':return `<details class="card admin-create-panel" id="admin-drivers"><summary><span>${adminIcon('drivers')} إضافة طيار جديد</span><small>بيانات الحساب والمركبة والمنطقة</small></summary><div class="admin-form-grid"><label>الاسم<input id="d-name" autocomplete="name" placeholder="اسم الطيار بالكامل"></label><label>رقم الهاتف<input id="d-phone" inputmode="tel" placeholder="01xxxxxxxxx"></label><label>إيميل الطيار (اختياري)<input id="d-email" type="email" autocomplete="off"></label><label>اسم المستخدم<input id="d-username" autocomplete="off" placeholder="حروف عربية أو إنجليزية"></label><label>كلمة المرور<input id="d-password" type="password" autocomplete="new-password" placeholder="10 أحرف على الأقل"></label><label>تأكيد كلمة المرور<input id="d-confirm" type="password" autocomplete="new-password"></label><label>المركبة<select id="d-vehicle"><option>موتوسيكل</option><option>سكوتر</option><option>عجلة</option><option>توك توك</option><option>سيارة</option><option>ميكروباص</option></select></label><label>المنطقة<select id="d-area">${options(state.areas)}</select></label></div><div class="admin-form-actions"><button onclick="addDriver()">${adminIcon('drivers')} حفظ الطيار</button></div></details>`;case 'admin-merchants':return `<section class="merchant-admin-page">
  ${Array.isArray(state.staff_permissions)?'':adminMerchantCreatePanel()}
  <div class="admin-list-heading"><h3>المحلات المسجلة</h3><span>${state.merchants.filter(m=>!m.deleted).length} محل</span></div><div class="admin-merchant-grid">${state.merchants.filter(m=>!m.deleted).map(m=>`<article class="card admin-merchant-card"><div class="admin-record-head"><span class="admin-section-symbol">${m.image?`<img src="${esc(m.image)}" alt="${esc(m.name)}" style="width:100%;height:100%;object-fit:contain;border-radius:inherit">`:adminIcon('store')}</span><div><h3><button type="button" class="secondary" data-staff-read onclick="openAdminMerchant(${m.id})">${esc(m.name)}</button></h3><p>${esc(m.category)}</p></div><span class="admin-state-badge ${m.active?'positive':'neutral'}">${m.active?'نشط':'متوقف'}</span></div><div class="admin-record-detail">${adminIcon('map')}<span>${esc(m.area)}<small>${esc(m.address||'لم يُضف عنوان')}</small></span></div><div class="row merchant-admin-actions"><button class="secondary" onclick="editMerchant(${m.id})">تعديل بيانات المحل</button><button class="secondary" onclick="toggleMerchant(${m.id},${m.active?'false':'true'})">${m.active?'إيقاف المحل مؤقتًا':'تشغيل المحل'}</button><button class="danger" onclick="deleteMerchant(${m.id})">حذف المحل</button></div></article>`).join('')||adminEmptyPanel('store','لم تُضف محلات بعد','ابدأ بإضافة بيانات أول محل وموقعه من النموذج بالأعلى.')}</div></section>`;case 'admin-categories':return adminCatalogCards('categories');case 'admin-settings':return `<div class="card" id="admin-settings"><h3>إعدادات الدفع والتوصيل</h3><label>رقم المحفظة</label><input id="s-wallet" value="${esc(state.settings.wallet)}"><label>رقم / حساب إنستاباي</label><input id="s-instapay" value="${esc(state.settings.instapay||'')}"><label>واتساب الشكاوى والمقترحات</label><input id="s-whatsapp" value="${esc(state.settings.whatsapp)}"><button onclick="saveSettings()">حفظ الأرقام</button></div>${notificationToneSettings()}`;case 'admin-delivery-rate':return parcelRateCard()+`<div class="card" id="admin-delivery-rate"><h3>توصيل طلبات المحلات والمطاعم والصيدليات</h3><label for="s-km-base-km">المسافة الأساسية (كم)</label><input id="s-km-base-km" type="number" min="0.001" max="10000" step="0.001" value="${esc(state.settings.delivery_base_km||'3')}" placeholder="مثلاً 3"><label for="s-km-base-fee">سعر المسافة من أول متر وحتى الحد بالجنيه</label><input id="s-km-base-fee" type="number" min="0" max="100000" step="0.01" value="${esc(state.settings.delivery_base_fee||'')}" placeholder="مثلاً 25"><label for="s-km-extra-rate">زيادة كل كيلومتر إضافي بالجنيه</label><input id="s-km-extra-rate" type="number" min="0" max="100000" step="0.01" value="${esc(state.settings.delivery_extra_rate||'')}" placeholder="مثلاً 5"><p class="muted">حدد السعر من أول متر وحتى المسافة الأساسية التي تختارها؛ وبعدها تُضاف زيادة كل كيلومتر زائد أو جزء منه. السعر يثبت على الطلب بعد تأكيده. اترك السعرين فارغين لإيقاف التسعير بالكيلومتر.</p><button onclick="saveKmRate()">حفظ تعريفة التوصيل</button><p>${state.settings.delivery_base_fee!==''&&state.settings.delivery_extra_rate!==''?'مفعّل: '+money(state.settings.delivery_base_fee)+' لأول '+esc(state.settings.delivery_base_km)+' كم، ثم '+money(state.settings.delivery_extra_rate)+' لكل كم إضافي':'غير مفعّل؛ أدخل سعر المسافة الأساسية والزيادة لتشغيله'}</p></div>`;case 'admin-ride-rates':return `<div class="card" id="admin-ride-rates"><h3>تعريفة المشاوير حسب المركبة</h3><p class="muted">لكل مركبة حدد المسافة من أول متر وسعرها حتى الحد الذي تختاره، ثم الزيادة لكل كيلومتر بعدها أو أي جزء منه. تقدر تترك السعرين فارغين حتى مراجعة المشوار من الإدارة.</p>${rideVehicles.map(v=>`<div class="ride-rate-row"><strong>${v.icon} ${v.label}</strong><label>المسافة الأساسية (كم)<input id="ride-km-${v.key}" type="number" min="0.001" max="10000" step="0.001" value="${esc(state.settings[v.key+'_base_km']||'3')}" placeholder="مثلاً 3"></label><label>سعرها بالجنيه<input id="ride-base-${v.key}" type="number" min="0" max="100000" step="0.01" value="${esc(state.settings[v.key+'_base']||'')}" placeholder="مثلاً 25"></label><label>زيادة كل كم بعدها<input id="ride-extra-${v.key}" type="number" min="0" max="100000" step="0.01" value="${esc(state.settings[v.key+'_extra']||'')}" placeholder="مثلاً 5"></label><button onclick="saveRideRate('${v.key}')">حفظ</button></div>`).join('')}</div>`;case 'admin-map-section':return `<div class="card" id="admin-map-section"><h3>خريطة الطلبات والمندوبين</h3><p class="map-legend">الأزرق موقع المحل، البرتقالي عنوان العميل، والأخضر آخر موقع شاركه المندوب. اضغط على العلامة للتفاصيل.</p><div id="admin-map" class="map"></div></div>`;case 'admin-services':return adminCatalogCards('services');default:return ''}}
function ownerTripAlerts(){
  const alerts=state.trip_proximity_alerts;
  if(!Array.isArray(alerts))return '';
  if(!alerts.length)return '<section class="card"><h2>تنبيهات القرب بعد الإلغاء أو الاعتذار</h2><p>لا توجد تنبيهات مسجّلة.</p></section>';
  const actions={driver_decline:'اعتذر الطيار عن العرض',driver_withdrawal:'اعتذر الطيار بعد قبول الطلب',customer_cancel:'ألغى العميل الطلب',admin_cancel:'ألغت الإدارة الطلب'};
  const timeText=seconds=>esc(adminOrderDateText(seconds*1000));
  const item=a=>`<article class="pill"><strong>طلب #${Number(a.order_id)} · ${esc(a.driver_name)}</strong><p>${actions[a.reason]||'انتهى التكليف'} · ${timeText(a.since)}</p><p>ظهر الطيار على بُعد ${Number(a.distance_m)} متر من عنوان التسليم · ${timeText(a.seen)} · دقة الموقع ±${Number(a.accuracy_m)} متر</p>${a.reviewed?'':`<button type="button" onclick="reviewTripAlert(${Number(a.order_id)},${Number(a.driver_id)})">تمت المراجعة</button>`}</article>`;
  const pending=alerts.filter(a=>!a.reviewed),reviewed=alerts.filter(a=>a.reviewed);
  return `<section class="card"><h2>تنبيهات القرب بعد الإلغاء أو الاعتذار (${pending.length})</h2><p>ظهور قرب عنوان التسليم يستدعي مراجعة الطلب مع العميل.</p>${pending.map(item).join('')}${reviewed.length?`<details><summary>تمت مراجعتها (${reviewed.length})</summary>${reviewed.map(item).join('')}</details>`:''}</section>`;
}
async function reviewTripAlert(orderId,driverId){
  try{await api('trip-alert/review',{order_id:orderId,driver_id:driverId});await refresh(true)}catch(e){alert(e.message)}
}
let bannerDraft=null;
let publishingOffers=false;
const bannerImageUploads=new Set();
function adminBannerOffers(){
  const saved=state.banner_editor;
  if(!saved)return '<section class="card">تعذّر تحميل العروض. حدّث الصفحة.</section>';
  if(!bannerDraft||(!bannerDraft.dirty&&bannerDraft.revision!==saved.revision)){
    const offers=saved.offers.map(o=>({...o}));
    bannerDraft={revision:saved.revision,offers,publishedOffers:offers.slice(),dirty:false};
  }
  const items=bannerDraft.offers;
  const cards=items.map((o,i)=>`<article>
    <label>مكان العرض<select onchange="editBannerOffer(${i},'slot',Number(this.value))">
      <option value="0">بانر ١ · أعلى الرئيسية</option>
      <option value="1" ${o.slot===1?'selected':''}>بانر ٢ · تحت الأقسام</option>
      <option value="2" ${o.slot===2?'selected':''}>بانر ٣ · أسفل بانر ٢</option>
    </select></label>
    <label>عنوان العرض<input required maxlength="80" data-offer-title="${i}" value="${esc(o.title)}" oninput="editBannerOffer(${i},'title',this.value)"></label>
    <label>التفاصيل (اختياري)<textarea rows="2" maxlength="180" oninput="editBannerOffer(${i},'detail',this.value)">${esc(o.detail)}</textarea></label>
    ${bannerProductFields(o,i)}
    <label>صورة العرض<input type="file" accept="image/*" aria-label="صورة العرض" onchange="uploadOfferArtwork(${i},this.files[0])" ${bannerImageUploads.has(o)?'disabled':''}></label>
    <p class="muted">لو اخترت منتجًا بدون رفع صورة للعرض، ستظهر صورة المنتج تلقائيًا.</p>
    ${bannerImageUploads.has(o)?'<p role="status">جارٍ تجهيز الصورة…</p>':''}
    ${o.image?`<div class="banner-image-preview"><img src="${esc(o.image)}" alt="${esc(o.title)}"><button type="button" class="secondary" onclick="editBannerOffer(${i},'image','');render()">إزالة الصورة</button></div>`:''}
    <label class="offer-visible"><input type="checkbox" ${o.visible?'checked':''} onchange="editBannerOffer(${i},'visible',this.checked)">عرض في البانر</label>
    <div class="banner-editor-actions"><button type="button" class="secondary" onclick="moveBannerOffer(${i},-1)" ${i===0?'disabled':''}>تقديم</button><button type="button" class="secondary" onclick="moveBannerOffer(${i},1)" ${i===items.length-1?'disabled':''}>تأخير</button><button type="button" class="secondary" onclick="removeBannerOffer(${i})">حذف</button></div></article>`).join('');
  return `<section class="card" id="banner-editor"><form onsubmit="publishOffers(event)">
    <p class="muted">تحت الأقسام مكان لبانرين صغيرين. اختار نفس رقم البانر لأكتر من عرض، ورتّبهم بأزرار تقديم وتأخير. كل عرض بيظهر لمدة ثانيتين بالتبادل مع عروض المتاجر. للمنتج اختار صورة مربعة وبيظهر السعر من المتجر تلقائيًا.</p>
    <div class="banner-editor-list">${cards||'<p>لا توجد عروض. أضف أول عرض للبانر.</p>'}</div>
    <div class="banner-editor-actions"><button type="button" class="secondary" onclick="addBannerOffer()" ${items.length>=20?'disabled':''}>إضافة عرض</button><button type="submit" ${publishingOffers||bannerImageUploads.size?'disabled':''}>نشر العروض</button></div>
    ${saved.revision!==bannerDraft.revision?'<p>اتغيّرت العروض من جلسة تانية. <button type="button" class="secondary" onclick="reloadBannerDraft()">تحميل النسخة المنشورة</button></p>':''}
    </form></section>`;
}
function bannerProductFields(o,i){
  const merchants=(state.merchants||[]).filter(m=>m.active&&!m.deleted);
  const products=(state.products||[]).filter(p=>p.merchant_id===Number(o.merchant_id)&&!p.deleted);
  const selected=products.find(p=>p.id===Number(o.product_id));
  return `<label>المتجر التابع له العرض<select onchange="setOfferMerchant(${i},this.value)"><option value="0">عرض تعريفي بدون متجر</option>${merchants.map(m=>`<option value="${m.id}" ${Number(o.merchant_id)===m.id?'selected':''}>${esc(m.name)} · ${esc(m.category)}</option>`).join('')}</select></label>
    ${o.merchant_id?`<label>المنتج أو الباقة<select onchange="setOfferProduct(${i},this.value)"><option value="0">تصفح المتجر فقط</option>${products.map(p=>`<option value="${p.id}" ${Number(o.product_id)===p.id?'selected':''}>${esc(p.name)}${p.active&&p.stock>0&&!p.price_pending?'':' — غير متاح حاليًا'}</option>`).join('')}</select></label>`:''}
    ${selected?`<p class="muted">مرتبط بـ ${esc(state.merchants.find(m=>m.id===Number(o.merchant_id))?.name||'المتجر')} · المتاح: ${esc(selected.stock)} · السعر: ${money(productPrice(selected))}${soldByWeight(selected)?' / كيلو':''}. زر السلة يضيف ${soldByWeight(selected)?'كيلو واحد':'وحدة واحدة'}، ويمكن تعديل الكمية في السلة.</p>`:'<p class="muted">اختر منتجًا لتفعيل الإضافة للسلة. يمكن تسجيل الباقة كمنتج بسعرها الكامل في المتجر ثم اختيارها هنا.</p>'}`;
}
function setOfferMerchant(i,value){
  editBannerOffer(i,'merchant_id',Number(value));
  editBannerOffer(i,'product_id',0);render();
}
function setOfferProduct(i,value){editBannerOffer(i,'product_id',Number(value));render()}
async function uploadOfferArtwork(i,file){
  if(!file)return;
  const draft=bannerDraft,offer=draft.offers[i];
  if(!offer||bannerImageUploads.has(offer))return;
  bannerImageUploads.add(offer);
  draft.dirty=true;
  render();
  try{
    const image=await compressMerchantPhoto(file,1440);
    const saved=await featureAPI('admin/banner-image',{image});
    if(bannerDraft===draft&&draft.offers.includes(offer))offer.image=saved.image;
  }catch(e){
    window.appNotify(e.message,{tone:'error'});
  }finally{
    bannerImageUploads.delete(offer);
    if(adminPage==='admin-banner-offers'&&state?.user?.role==='admin')render();
  }
}
function editBannerOffer(i,key,value){
  bannerDraft.offers[i][key]=value;
  bannerDraft.dirty=true;
}
function addBannerOffer(){
  if(bannerDraft.offers.length>=20)return;
  bannerDraft.offers.push({title:'',detail:'',visible:true});
  bannerDraft.dirty=true;
  render();
  document.querySelector('[data-offer-title="'+(bannerDraft.offers.length-1)+'"]')?.focus();
}
function moveBannerOffer(i,step){
  const offers=bannerDraft.offers;
  if(i+step<0||i+step>=offers.length)return;
  [offers[i],offers[i+step]]=[offers[i+step],offers[i]];
  bannerDraft.dirty=true;
  render();
}
async function removeBannerOffer(i){
  const draft=bannerDraft, offer=draft?.offers[i];
  if(!offer||publishingOffers)return;
  const publishedIndex=draft.publishedOffers.indexOf(offer);
  if(publishedIndex<0){
    draft.offers.splice(i,1);
    draft.dirty=true;
    render();
    return;
  }
  if(!await window.appConfirm('حذف «'+offer.title+'» من تطبيق العميل؟',{title:'حذف العرض',confirmText:'حذف العرض'}))return;
  if(bannerDraft!==draft||publishingOffers||draft.offers[i]!==offer)return;
  publishingOffers=true;
  try{
    const saved=await featureAPI('admin/banner-offers',{action:'remove',revision:draft.revision,index:publishedIndex});
    draft.offers.splice(i,1);
    draft.publishedOffers.splice(publishedIndex,1);
    draft.revision=saved.revision;
    if(state?.banner_editor&&state.banner_editor.revision<=saved.revision)state.banner_editor=saved;
    window.appNotify('تم حذف العرض من تطبيق العميل',{tone:'success'});
  }catch(e){
    window.appNotify(e.message,{tone:'error'});
    await refresh(true);
  }finally{
    publishingOffers=false;
    if(adminPage==='admin-banner-offers'&&state?.user?.role==='admin')render();
  }
}
function reloadBannerDraft(){
  bannerDraft=null;
  render();
}
async function publishOffers(event){
  event.preventDefault();
  if(publishingOffers||bannerImageUploads.size)return;
  const draft=bannerDraft;
  publishingOffers=true;
  try{
    const saved=await featureAPI('admin/banner-offers',{revision:draft.revision,offers:draft.offers});
    state.banner_editor=saved;
    bannerDraft=null;
    window.appNotify('تم نشر العروض',{tone:'success'});
    render();
  }catch(e){
    window.appNotify(e.message,{tone:'error'});
    await refresh(true);
  }finally{
    publishingOffers=false;
    if(adminPage==='admin-banner-offers'&&state?.user?.role==='admin')render();
  }
}

let editingStoreGroupId=0,storeGroupBusy=false;
function adminStoreGroups(){
  const groups=state.store_groups||[];
  const group=groups.find(item=>item.id===editingStoreGroupId);
  const members=new Set(group?.merchant_ids||[]);
  const shops=(state.merchants||[]).filter(shop=>!shop.deleted);
  const categories=(state.categories||[]).filter(c=>!c.deleted);
  const byId=new Map(shops.map(shop=>[shop.id,shop]));
  const byCategory=new Map();
  for(const shop of shops){
    if(!byCategory.has(shop.category))byCategory.set(shop.category,[]);
    byCategory.get(shop.category).push(shop);
  }
  function listing(item,stores,custom){
    return `<details style="padding:12px 0;border-top:1px solid #eee;overflow-wrap:anywhere">
      <summary style="cursor:pointer">${custom&&item.logo?`<img loading="lazy" width="40" height="40" style="vertical-align:middle;object-fit:contain;border-radius:10px" src="${esc(item.logo)}" alt="">`:''}
        <strong>${esc(item.name)}</strong> · ${stores.length} محل · ${item.active?'ظاهرة':'مخفية'}
      </summary>
      ${stores.length?`<ul style="max-height:220px;overflow:auto;padding-inline-start:22px">${stores.map(shop=>`<li>${esc(shop.name)}${shop.area?' · '+esc(shop.area):''}${shop.active?'':' · غير مفعّل'}</li>`).join('')}</ul>`:'<p class="muted">مفيش محلات مضافة حاليًا.</p>'}
      ${custom?`<button type="button" class="secondary" onclick="editStoreGroup(${item.id})">تعديل المجموعة</button>`:''}
    </details>`;
  }
  return `<form id="store-group-editor" class="card stack" onsubmit="saveStoreGroup(event,${group?.id||0})">
    <h3>${group?'تعديل المجموعة':'إضافة مجموعة جديدة'}</h3>
    <label for="store-group-name">اسم المجموعة</label>
    <input id="store-group-name" name="group_name" maxlength="60" required placeholder="مثلاً الحلويات" value="${esc(group?.name||'')}">
    <label for="store-group-logo">لوجو المجموعة (اختياري)</label>
    <img id="store-group-preview" width="80" height="80" style="object-fit:contain;border-radius:14px" alt="معاينة اللوجو" ${group?.logo?'src="'+esc(group.logo)+'"':'hidden'}>
    <input type="file" id="store-group-logo" name="logo" accept="image/*" onchange="previewGroupLogo(this)">
    ${group?.logo?'<label class="store-group-check"><input type="checkbox" name="remove_logo" onchange="previewGroupLogo(this)"> إزالة اللوجو</label>':''}
    <small class="muted">المجموعة المفعّلة بتظهر في الرئيسية حتى لو فاضية. جواها بيظهر بس المحلات المتاحة اللي اخترتها.</small>
    <label class="store-group-check"><input type="checkbox" name="active" ${group?.active===0?'':'checked'}> إظهار المجموعة للعميل</label>
    <fieldset class="store-group-fieldset"><legend>محلات المجموعة</legend>
      ${shops.length?`<input type="search" data-admin-filter aria-label="ابحث في المحلات المسجلة" placeholder="ابحث عن محل" oninput="filterStoreGroupShops(this)">
      <div class="store-group-shop-list">${shops.map(shop=>`<label class="store-group-check" data-store-group-shop><input type="checkbox" name="merchant_id" value="${shop.id}" ${members.has(shop.id)?'checked':''}>
        <span>${esc(shop.name)} · ${esc(shop.category)} · ${esc(shop.area)}${shop.active?'':' · غير مفعّل'}</span></label>`).join('')}</div>`:'<p class="muted">أضف محلًا من صفحة المحلات والمطاعم عشان تقدر تختاره هنا.</p>'}
    </fieldset>
    <div class="row"><button type="submit">حفظ المجموعة</button>${group?`<button type="button" class="secondary" onclick="deleteStoreGroup(${group.id})">حذف المجموعة</button>`:''}</div>
    ${group?'<button type="button" class="secondary" onclick="editStoreGroup(0)">إلغاء التعديل وفتح مجموعة جديدة</button>':''}
  </form>
  <section class="card" id="saved-store-groups">
    <h3>المجموعات المسجلة (${groups.length})</h3>
    ${groups.map(item=>listing(item,item.merchant_ids.map(id=>byId.get(id)).filter(Boolean),true)).join('')||'<p class="muted">أي مجموعة جديدة هتظهر هنا بعد الحفظ.</p>'}
  </section>
  <section class="card" id="store-group-categories">
    <h3>أقسام المحلات (${categories.length})</h3>
    ${categories.map(item=>listing(item,byCategory.get(item.name)||[],false)).join('')}
  </section>`;
}
function editStoreGroup(id){
  if(storeGroupBusy)return;
  editingStoreGroupId=id;
  render();
  $('store-group-name')?.focus();
}
function filterStoreGroupShops(input){
  const query=normalizeSearch(input.value);
  for(const row of input.form.querySelectorAll('[data-store-group-shop]')){
    row.hidden=!!query&&!matchesSearch(row.textContent,query);
  }
}
function previewGroupLogo(input){
  const fields=input.form.elements,preview=$('store-group-preview');
  if(input===fields.remove_logo&&input.checked)fields.logo.value='';
  const file=fields.logo.files[0];
  if(file&&fields.remove_logo)fields.remove_logo.checked=false;
  if(preview.src.startsWith('blob:'))URL.revokeObjectURL(preview.src);
  const saved=state.store_groups?.find(g=>g.id===editingStoreGroupId)?.logo;
  const src=file?URL.createObjectURL(file):fields.remove_logo?.checked?'':saved;
  preview.hidden=!src;
  if(src)preview.src=src;
  else preview.removeAttribute('src');
}
async function saveStoreGroup(event,id){
  event.preventDefault();
  const form=event.currentTarget;
  const fields=new FormData(form);
  if(storeGroupBusy||form.dataset.saving)return;
  form.dataset.saving='1';
  try{
    const data={id,name:fields.get('group_name'),active:fields.has('active'),
      merchant_ids:fields.getAll('merchant_id').map(Number)};
    const file=fields.get('logo');
    if(file?.size)data.logo=await compressMerchantPhoto(file,320,120000);
    else if(fields.has('remove_logo'))data.logo='';
    if(form.isConnected)await updateStoreGroups(data);
  }catch(error){appNotify(error.message,{tone:'error'})}
  finally{delete form.dataset.saving}

}
async function deleteStoreGroup(id){
  if(storeGroupBusy)return;
  const group=state.store_groups?.find(item=>item.id===id);
  if(!group||!await appConfirm('حذف مجموعة «'+group.name+'» من تطبيق العميل؟',{title:'حذف المجموعة',confirmText:'حذف'}))return;
  await updateStoreGroups({id,action:'delete'});
}
async function updateStoreGroups(data){
  if(storeGroupBusy)return;
  storeGroupBusy=true;
  const snapshot=state;
  try{
    const result=await featureAPI('admin/store-groups',data);
    if(state?.user?.role!=='admin'||snapshot.user.id!==state.user.id)return;
    state.store_groups=result.store_groups;
    editingStoreGroupId=0;
    if(adminPage==='admin-store-groups')render();
    appNotify(data.action==='delete'?'تم حذف المجموعة':data.active?'تم حفظ المجموعة في أقسام العميل':'تم حفظ المجموعة وهي مخفية',{tone:'success'});
  }catch(error){appNotify(error.message,{tone:'error'})}
  finally{storeGroupBusy=false}
}

function adminNeedsProducts(){return ['admin-banner-offers','admin-products','admin-product-import','admin-categories','admin-services','admin-merchants'].includes(adminPage)}
function adminDriverAnnouncementForm(){
  if(Array.isArray(state.staff_permissions))return '';
  const drivers=(state.drivers||[]).filter(driver=>!driver.disabled);
  return `<form class="card stack" onsubmit="sendDriverAnnouncement(event)"><h2>إشعارات الطيارين</h2>
    <label>إرسال إلى<select name="recipient"><option value="">كل الطيارين</option>${drivers.map(driver=>`<option value="${Number(driver.id)}">${esc(driver.name)}${driver.phone?' · '+esc(driver.phone):''}</option>`).join('')}</select></label>
    <label>الرسالة<textarea name="message" maxlength="1000" required rows="3"></textarea></label>
    <button type="submit" ${drivers.length?'':'disabled'}>إرسال الإشعار</button></form>`;
}
let pendingDriverAnnouncement=null;
async function sendDriverAnnouncement(event){
  event.preventDefault();
  const form=event.currentTarget;
  const body=form.elements.message.value.trim();
  if(!body){appNotify('اكتب الرسالة الأول',{tone:'error'});return}
  const select=form.elements.recipient;
  const driver_id=select.value?Number(select.value):null;
  if(!await appConfirm('إرسال الإشعار إلى '+select.selectedOptions[0].textContent+'؟',
    {title:'تأكيد الإرسال',confirmText:'إرسال'}))return;
  try{
    const previous=pendingDriverAnnouncement;
    const request_id=previous?.body===body&&previous.driver_id===driver_id
      ?previous.request_id:(crypto.randomUUID?.()||Date.now()+'_'+Math.random().toString(36).slice(2));
    pendingDriverAnnouncement={driver_id,body,request_id};
    await api('admin/driver-announcements',pendingDriverAnnouncement);
    pendingDriverAnnouncement=null;
    form.reset();
    appNotify('تم إرسال الإشعار',{tone:'success'});
  }catch(e){appNotify(e.message,{tone:'error'})}
}
function renderAdmin(){if(adminNeedsProducts()&&state.admin_products_loaded===false)return `<section class="card" role="status"><h2>جارٍ تحميل المنتجات…</h2><p>يمكنك الرجوع للملخص ومتابعة عملك.</p><button onclick="refresh(true)">إعادة المحاولة</button><button class="secondary" onclick="openAdminPage('admin-overview')">الرجوع للملخص</button></section>`;const section=id=>adminSectionHTML(id);const staff=Array.isArray(state.staff_permissions);if(staff&&!state.staff_permissions.includes(adminPage))adminPage=state.staff_permissions[0]||'admin-overview';let content='';if(adminPage==='admin-banner-offers')content=adminBannerOffers();else if(adminPage==='admin-orders'){content=ownerTripAlerts()+adminOrdersStudio()}else if(adminPage==='admin-driver-list'){content=adminDriverAnnouncementForm()+driverDirectory()+section('admin-drivers')}else if(adminPage==='admin-driver-shifts')content=adminDriverShifts();else if(adminPage==='admin-overview')content=ownerTripAlerts()+adminOverview();else if(adminPage==='admin-wallets')content=adminDriverWallets();else if(adminPage==='admin-cash')content=adminDriverWallets();else if(adminPage==='admin-chat-archive')content=adminChatArchive();else if(adminPage==='admin-ratings')content=adminRatings();else if(adminPage==='admin-payment')content=adminPaymentNumbers();else if(adminPage==='admin-team')content=adminTeamPage();else if(adminPage==='admin-featured')content=adminFeatured();else if(adminPage==='admin-customers')content=adminCustomers();else if(adminPage==='admin-support')content=adminSupport();else if(adminPage==='admin-shop-ledger')content=adminShopLedger();else if(adminPage==='admin-daily')content=adminDailyLedger();else if(adminPage==='admin-activity')content=adminActivityPage();else if(adminPage==='admin-products')content=adminProductStudio();else if(adminPage==='admin-store-groups')content=adminStoreGroups();else if(adminPage==='admin-product-import')content=adminProductImportPage();else if(adminPage==='admin-merchants'&&selectedAdminMerchantId)content=adminMerchantPage();else if(adminPage==='admin-delivery-rate')content=`<div class="admin-section-intro"><span>الأسعار</span><h2>أسعار التوصيل والمشاوير</h2><p>حدد سعر المسافة الأساسية وزيادتها للتوصيل ولكل مركبة، ثم احفظ التعديل.</p></div>`+section('admin-delivery-rate')+section('admin-ride-rates');else if(adminPage==='admin-map-section')content=`<div class="admin-section-intro"><span>المتابعة المباشرة</span><h2>خريطة الطلبات والطيارين</h2><p>تابع مواقع الطلبات وآخر موقع شاركه الطيار.</p></div>`+section('admin-map-section');else if(adminPage==='admin-commission')content=adminCommissionStudio();else content=(['admin-categories','admin-settings'].includes(adminPage)?`<div class="admin-section-intro"><span>${adminPage==='admin-settings'?'ضبط الحساب':'تنظيم الكتالوج'}</span><h2>${adminPage==='admin-settings'?'الإعدادات':'الأقسام'}</h2><p>${adminPage==='admin-settings'?'بيانات الدفع والحساب والدعم في مكان واحد.':'راجع الأقسام وحالة ظهورها للعملاء.'}</p></div>`:'')+section(adminPage)+(adminPage==='admin-settings'?emailRecoveryPanel()+supportSettingsPanel()+googleMapsSettingsPanel():'');const current=adminNavigation.find(n=>n.id===adminPage)||adminNavigation[0];const allowed=adminNavigation.filter(n=>!staff||state.staff_permissions.includes(n.id));return `<div class="admin-layout"><aside id="admin-navigation" class="admin-sidebar" aria-label="قائمة الإدارة"><div class="admin-sidebar-brand"><span class="admin-sidebar-mark">${adminIcon('flame')}</span><div><strong>ولعه<span class="admin-brand-dot">.</span></strong><small>مركز الإدارة والتشغيل</small></div><button class="admin-menu-close" aria-label="إغلاق القائمة" onclick="toggleAdminMenu(false)">${adminIcon('close')}</button></div><label class="admin-nav-search">${adminIcon('search')}<input type="search" placeholder="ابحث عن قسم…" aria-label="ابحث في أقسام الإدارة" oninput="filterAdminNavigation(this.value)"></label><div class="admin-sidebar-links">${['نظرة عامة','التشغيل والمتابعة','المتجر والكتالوج','المالية والتسعير','العلاقات والإدارة'].map(group=>{const items=allowed.filter(n=>n.group===group);return items.length?`<div class="admin-nav-group"><h3>${group}</h3>${items.map(n=>`<button data-nav-label="${n.label}" class="admin-nav-card ${n.id===adminPage?'on':''}" aria-current="${n.id===adminPage?'page':'false'}" onclick="toggleAdminMenu(false);openAdminPage('${n.id}')"><span class="admin-nav-icon">${adminIcon(n.icon)}</span><span class="admin-nav-text">${n.label}</span>${n.id==='admin-orders'&&state.orders.filter(o=>!['delivered','cancelled','returned'].includes(o.status)).length?`<b class="admin-nav-count">${state.orders.filter(o=>!['delivered','cancelled','returned'].includes(o.status)).length}</b>`:''}</button>`).join('')}</div>`:''}).join('')}<p class="admin-nav-empty" hidden>لا يوجد قسم بهذا الاسم</p></div><div class="admin-sidebar-footer"><span class="admin-live-dot"></span><span>ولعه · إدارة أبسط كل يوم</span><button aria-label="تفعيل إشعارات الطلبات" title="تفعيل إشعارات الطلبات" onclick="enableNotifications()">${adminIcon('bell')}</button></div></aside><button class="admin-menu-backdrop" aria-label="إغلاق القائمة" onclick="toggleAdminMenu(false)"></button><section id="admin-workspace" class="admin-workspace ${staff?'staff-view':''} ${adminPage==='admin-map-section'?'delivery-map-workspace':''}"><div class="admin-topbar"><div class="admin-breadcrumb"><button class="admin-menu-open" aria-label="فتح قائمة الإدارة" aria-expanded="false" aria-controls="admin-navigation" onclick="toggleAdminMenu(true)">${adminIcon('menu')}</button><span>لوحة التحكم</span><span class="admin-crumb-arrow">/</span><strong>${current.label}</strong></div><div class="admin-topbar-actions"><span class="admin-today">${esc(new Date().toLocaleDateString('ar-EG',{timeZone:'Africa/Cairo',day:'numeric',month:'long',year:'numeric'}))}</span><button title="تحديث البيانات" aria-label="تحديث البيانات" onclick="refresh(true)">${adminIcon('refresh')}</button></div></div>${staff?'<p class="staff-notice">صلاحية عرض فقط · الإدارة المالية والتعديل للمسؤول الرئيسي.</p>':''}<div class="admin-page-content" data-admin-page="${adminPage}">${adminPage==='admin-overview'?content:adminPolishedPage(current,content)}</div></section></div>`}

function supportSettingsPanel(){let wa=String(state?.settings?.whatsapp||featureConfig.whatsapp||'').replace(/\D/g,'');if(wa.startsWith('01')&&wa.length===11)wa='2'+wa;return `<section class="support-settings card"><h3>الدعم والتواصل</h3><p>تواصل مع إدارة ولعه أو راجع رسائل الدعم.</p><div class="row"><button onclick="openSupport()">${tab==='driver'?driverIcon('chat'):'💬'} تواصل مع الدعم</button>${wa?`<a class="route-link" target="_blank" rel="noopener" href="https://wa.me/${wa}">واتساب الشكاوى والمقترحات</a>`:''}</div></section>`}
function paintSupport(){$('support-dock')?.remove();let latest=Math.max(0,...(state?.support_tickets||[]).map(t=>t.id));if(state?.user?.role==='admin'&&lastSupportId!==null&&latest>lastSupportId&&window.Notification?.permission==='granted')new Notification('ولعه · رسالة دعم جديدة',{body:'افتح إشعارات الدعم لمراجعة الرسالة'});lastSupportId=state?.user?.role==='admin'?latest:null}
async function openSupport(){if(state&&!previewMode)await refresh();let existing=$('support-dialog');if(existing)existing.remove();let el=document.createElement('dialog');el.id='support-dialog';el.innerHTML=`<h2>دعم ولعه</h2><button aria-label="إغلاق الدعم" onclick="$('support-dialog').close();$('support-dialog').remove()">إغلاق</button>${!state||previewMode?'<p>سجل الدخول لإرسال رسالة للدعم، أو تواصل من أيقونة واتساب.</p>':`<p>${state.ai_ready?'تقدر تسأل البوت أو تبعت للمسؤول.':'ابعت للمسؤول وسيرد عليك هنا.'}</p>${state.ai_ready?'<label><input id="support-ai" type="checkbox" style="width:auto"> استخدام بوت الذكاء الاصطناعي (رسالتك ستُرسل لخدمة OpenAI، لا تكتب بيانات طبية أو كلمات مرور)</label>':''}<label>رسالتك</label><textarea id="support-message" maxlength="1000"></textarea><button id="support-send" onclick="sendSupport()">إرسال للدعم</button><p id="support-result" role="status"></p><h3>رسائلك والردود</h3>${(state.support_tickets||[]).map(t=>`<div class="pill"><p>${esc(t.message)}</p><p>${esc(t.answer||'بانتظار المسؤول')}</p></div>`).join('')}`}`;document.body.append(el);el.showModal()}
async function sendSupport(){let button=$('support-send');button.disabled=true;try{let v=await featureAPI('support',{message:$('support-message').value,use_ai:!!$('support-ai')?.checked});$('support-result').textContent=v.answer;$('support-message').value='';await refresh()}catch(e){$('support-result').textContent=e.message}finally{button.disabled=false}}

function emailRecoveryPanel(){if(state?.user.role==='admin')return adminRecoverySettings();if(state?.user.role==='driver')return `<section class="card"><h3>إيميل الطيار</h3><p>${esc(state.user.email||'لم يحدد المسؤول إيميلًا بعد')}</p><p>الإيميل يحدده ويعدّله المسؤول من الداشبورد فقط.</p></section>`;return `<section class="card"><h3>بريد استرجاع الحساب</h3><p>${state.user.email?'بريدك المؤكد: '+esc(state.user.email):'اربط بريدًا مؤكدًا لتقدر تسترجع كلمة المرور بنفسك.'}</p><label>البريد الإلكتروني</label><input id="link-email" type="email"><button onclick="requestOTP('link')">إرسال رمز التأكيد</button><p id="otp-status" role="status"></p><label>رمز التأكيد</label><input id="link-code" maxlength="6" inputmode="numeric"><label>كلمة المرور الحالية</label><input id="link-password" type="password" autocomplete="current-password"><button onclick="linkRecoveryEmail()">تأكيد وربط البريد</button></section>`}
async function linkRecoveryEmail(){try{await featureAPI('auth/link-email',{challenge_id:authChallenge,code:$('link-code').value.trim(),current_password:$('link-password').value});authChallenge='';await refresh();alert('تم ربط البريد المؤكد بحسابك.')}catch(e){alert(e.message)}}

function cleanupCustomerArchive(){if(!state||tab!=='customer'||previewMode)return;const active=new Set(state.orders.filter(o=>!['delivered','cancelled','returned'].includes(o.status)).map(chatKey));for(const cache of [chatCache,chatDrafts])for(const key of cache.keys())if(!active.has(key))cache.delete(key);if(trackingOrderId&&!state.orders.some(o=>o.id===trackingOrderId))trackingOrderId=null}
function walletLimitText(limit) {
  return limit == null ? 'بدون حد' : ledgerCurrency(limit);
}
function walletCashLimitFields(driverId, wallet) {
  const status = wallet.cash_limit_blocked ? ' · استقبال الطلبات متوقف' : '';
  return `<p><strong>حد الكاش غير المسوّى</strong> · ${walletLimitText(wallet.cash_limit)}${status}</p>
    <label>حد الكاش بالجنيه
      <input id="wallet-cash-limit-${driverId}" type="number" min="0.01" max="100000" step="0.01"
        value="${wallet.cash_limit ?? ''}" placeholder="مثلاً 500">
    </label>
    <p class="muted">الطيار يكمل الطلب الجاري. استقبال الطلبات الجديدة يتوقف عند بلوغ الحد. اترك الخانة فارغة لإلغاء الحد.</p>
    <button type="button" class="secondary" onclick="changeWallet(${driverId},'cash_limit')">حفظ حد الكاش</button>`;
}
function walletDebtLimitFields(driverId,debt) {
  if(!debt)return '';
  const status={open:'',grace:' · داخل مبلغ السماح',blocked:' · الطلبات الجديدة متوقفة'}[debt.state];
  return `<p><strong>صافي حساب الطيار مع ولعه</strong> · ${ledgerCurrency(debt.balance_cents/100)}${status}</p>
    <div class="wallet-fields">
      <label>حد المديونية (جنيه)<input id="wallet-debt-limit-${driverId}" type="number" min="0.01" max="100000" step="0.01"
        value="${debt.limit_cents==null?'':debt.limit_cents/100}" placeholder="بدون حد"></label>
      <label>مبلغ السماح (جنيه)<input id="wallet-debt-grace-${driverId}" type="number" min="0" max="100000" step="0.01"
        value="${debt.grace_cents/100}"></label>
    </div>
    <p class="muted">يبدأ التنبيه عند حد المديونية، وتتوقف الطلبات الجديدة عند الحد زائد السماح. لإلغاء الحد، امسح الحد واكتب صفر في السماح.</p>
    <button type="button" class="secondary" onclick="changeWallet(${driverId},'debt_limit')">حفظ حد المديونية والسماح</button>`;
}
function protectedWalletPage(){if(!state.wallet_unlocked)return `<section class="card wallet-lock-card"><div class="wallet-lock-icon">🔒</div><h2>محافظ الطيارين</h2><p>اكتب كلمة سر لوحة التحكم لعرض الأرصدة والتسويات. تقفل الصفحة تلقائيًا بعد خمس دقائق.</p><label>كلمة سر لوحة التحكم<input id="wallet-unlock-password" type="password" autocomplete="current-password" onkeydown="if(event.key==='Enter')unlockWallets()"></label><button onclick="unlockWallets()">فتح المحافظ ←</button><p id="wallet-unlock-status" role="status"></p></section>`;const wallets=state.drivers.map(d=>({driver:d,w:state.driver_wallets?.[d.id]})).filter(x=>x.w),sum=key=>wallets.reduce((n,x)=>n+Number(x.w[key]||0),0),metric=(label,value,detail)=>`<div class="wallet-metric"><span>${label}</span><strong>${ledgerCurrency(value)}</strong><small>${detail}</small></div>`;return `<section class="wallet-page"><div class="wallet-heading"><div><span>الحسابات والتسويات</span><h2>محافظ الطيارين</h2><p>افتح بطاقة الطيار لمراجعة حركاته أو تسجيل تسوية.</p></div><button class="secondary" onclick="lockWallets()">🔒 قفل المحافظ</button></div><div class="wallet-overview">${metric('صافي مستحقات الطيارين',sum('balance'),'المتبقي في المحافظ')}${metric('حصة ولعه القائمة',sum('commission_due'),'لم تسجل تسويتها')}${metric('الكاش غير المسوّى',sum('cash_due'),'محصل عند الطيارين')}<div class="wallet-metric"><span>سجل الصرف</span><strong>محفوظ</strong><small>تفاصيل التسويات في حركة الصرف والسجل</small></div></div><div class="wallet-driver-list">${wallets.map(({driver:d,w})=>`<details class="wallet-driver-card"><summary><span class="wallet-avatar">${esc((d.name||'ط').trim().charAt(0))}${d.photo?`<img src="${esc(d.photo)}" alt="صورة ${esc(d.name)}" loading="lazy" onerror="this.remove()">`:''}</span><span class="wallet-driver-title"><strong>${esc(d.name)}</strong><small>${esc(d.email||'بريد لم يُضف بعد')} · رقم الطيار #${d.id}</small></span><span class="wallet-driver-balance"><small>رصيده الحالي</small><strong>${ledgerCurrency(w.balance)}</strong></span><span class="wallet-chevron">⌄</span></summary><div class="wallet-driver-body"><div class="wallet-driver-stats">${metric('مستحق الطيار',w.balance,'المتبقي للصرف')}<div class="wallet-metric"><span>حالة الحساب</span><strong>${Math.abs(w.balance)+Math.abs(w.commission_due)+Math.abs(w.cash_due)<.001?'تمت التسوية':'قيد التسوية'}</strong><small>العمليات السابقة في الأرشيف</small></div>${metric('حصة ولعه',w.commission_due,'قائمة للتسوية')}${metric('عهدة الكاش',w.cash_due,'لم تسوَّ بعد')}</div><details class="wallet-actions"><summary>⚙ إدارة الرصيد والتسوية</summary><div class="wallet-private"><p class="muted">كل إجراء يسجل في سجل المراجعة ويحتاج كلمة السر وسببًا واضحًا.</p><div class="wallet-fields"><label>المبلغ (الخصم التأديبي أو تخفيض المديونية بالموجب)<input id="wallet-amount-${d.id}" type="number" step="0.01" placeholder="مثلاً 50 أو -50"></label><label>سبب العملية أو بيانات استلام الفلوس<input id="wallet-reason-${d.id}" maxlength="300"></label><label>كلمة سر لوحة التحكم<input id="wallet-password-${d.id}" type="password" autocomplete="current-password"></label></div><div class="wallet-action-buttons"><button onclick="changeWallet(${d.id},'adjust')">إضافة / خصم</button><button onclick="changeWallet(${d.id},'credit')">تخفيض المديونية / إضافة رصيد</button><button onclick="changeWallet(${d.id},'discipline')">خصم تأديبي</button><button onclick="changeWallet(${d.id},'cash')">تسجيل استلام الكاش والمديونية</button><button onclick="changeWallet(${d.id},'pay')">تسجيل صرف المستحقات</button><button class="wallet-settle-button" onclick="settleDriverWallet(${d.id})">تسوية كل مبالغ الطيار وتصفيرها</button></div><label>بريد الطيار المرتبط بالمحفظة<input id="wallet-email-${d.id}" type="email" value="${esc(d.email||'')}"></label><button class="secondary" onclick="changeWallet(${d.id},'identity')">حفظ بريد الطيار</button>${walletDebtLimitFields(d.id,w.debt)}${walletCashLimitFields(d.id,w)}<p id="wallet-status-${d.id}" role="status"></p></div></details><details class="wallet-history"><summary>سجل المشاوير · ${w.entries.length}</summary><div class="wallet-history-list">${w.entries.map(o=>`<div class="wallet-history-row"><strong>طلب #${displayOrderNumber(o)}</strong><span>صافي ولعه ${ledgerCurrency(o.commission_cents/100)}${o.original_delivery_fee!=null&&o.discount_cents?` · خصم تحمّلته ولعه ${ledgerCurrency(o.discount_cents/100)}`:``}</span><span>صافي الطيار ${ledgerCurrency(o.driver_earning_cents/100)}</span><b>${o.driver_earning_paid?'تم الصرف':'بانتظار الصرف'}</b></div>`).join('')||'<p class="muted">لا توجد مشاوير مكتملة.</p>'}</div></details><details class="wallet-history"><summary>التعديلات والتسويات · ${w.adjustments.length+w.audit.length}</summary><div class="wallet-history-list">${w.adjustments.map(a=>`<div class="wallet-history-row"><strong>${ledgerCurrency(a.amount_cents/100)}</strong><span>${({discipline:'خصم تأديبي · ',credit:'تخفيض المديونية / إضافة رصيد · ',bonus:'بونص الطيار · '}[a.kind]||'')}${esc(a.reason)}</span><span>${esc(a.at)}</span><b>${a.settled?'تمت التسوية':'قائم'}</b></div>`).join('')}${w.audit.map(a=>{let detail;try{detail=JSON.parse(a.details)}catch{return ''}return `<div class="wallet-history-row"><strong>${esc({adjust:'تعديل الرصيد',discipline:'خصم تأديبي',cash:'استلام الكاش',pay:'صرف المستحقات',settle:'تصفير بالتسوية',identity:'ربط البريد',cash_limit:'تعديل حد الكاش',debt_limit:'تعديل حد المديونية والسماح',credit:'تخفيض المديونية / إضافة رصيد'}[a.action]||a.action)}</strong><span>${esc(a.at)} · ${esc(detail.intent.reason)}</span><span>قبل ${a.action==='cash_limit'?walletLimitText(detail.before.cash_limit):ledgerCurrency(detail.before.balance)} · بعد ${a.action==='cash_limit'?walletLimitText(detail.after.cash_limit):ledgerCurrency(detail.after.balance)}</span></div>`}).join('')||'<p class="muted">لا توجد تسويات جديدة.</p>'}</div></details></div></details>`).join('')||'<div class="card">أضف حسابات الطيارين أولًا.</div>'}</div></section>`}
async function unlockWallets(){const input=$('wallet-unlock-password'),wallet_password=input.value;input.value='';try{await featureAPI('admin/wallet/unlock',{wallet_password});await refresh();setTimeout(()=>{if(state&&tab==='admin'){state.wallet_unlocked=false;state.driver_wallets={};if(['admin-wallets','admin-cash'].includes(adminPage))render()}},300000)}catch(e){if($('wallet-unlock-status'))$('wallet-unlock-status').textContent=e.message}}
async function lockWallets(){try{await featureAPI('admin/wallet/lock',{});await refresh()}catch(e){alert(e.message)}}
async function settleDriverWallet(id){if(!await window.appConfirm('تأكيد استلام وتسوية كل مستحقات الطيار وعهدة الكاش وحصة ولعه؟ سيتم تصفير المبالغ الحالية وتبقى تفاصيلها في حركة الصرف والسجل.'))return;const reason=$('wallet-reason-'+id);if(reason&&!reason.value.trim())reason.value='تسوية كاملة بعد استلام وسداد المستحقات';changeWallet(id,'settle')}
const walletRequests=new Map(),walletBusy=new Set();
async function changeWallet(id,action){if(walletBusy.has(id))return;const limitAction=['cash_limit','debt_limit'].includes(action),amountField=$(limitAction?'wallet-'+action.replace('_','-')+'-'+id:'wallet-amount-'+id),graceField=action==='debt_limit'?$('wallet-debt-grace-'+id):null;if(limitAction&&!amountField.reportValidity()||graceField&&!graceField.reportValidity())return;const reason=$('wallet-reason-'+id).value.trim(),amount=amountField.value,email=$('wallet-email-'+id).value,wallet_password=$('wallet-password-'+id).value;$('wallet-password-'+id).value='';if(!wallet_password)return $('wallet-status-'+id).textContent='اكتب كلمة سر لوحة التحكم لكل عملية';if(reason.length<3)return $('wallet-status-'+id).textContent='اكتب سبب التعديل أو التسوية';if(action==='discipline'){if(!Number.isFinite(Number(amount))||Number(amount)<=0)return $('wallet-status-'+id).textContent='اكتب مبلغ الخصم التأديبي بالموجب';const driver=state.drivers.find(d=>d.id===id);if(!await window.appConfirm('خصم '+money(Number(amount))+' من مستحقات '+(driver?.name||'الطيار')+'؟',{title:'خصم تأديبي',confirmText:'تأكيد الخصم',tone:'danger'}))return}if(['settle','cash','pay'].includes(action)&&!await window.appConfirm(action==='settle'?'تأكيد تسوية المستحقات والكاش والمديونية بالكامل بعد استلام أو صرف الفلوس؟':'تأكيد تسجيل استلام أو صرف الفلوس بالفعل؟'))return;const changes={driver_id:id,action,reason,amount,email};
if(graceField)changes.grace=graceField.value;
const intent=JSON.stringify(changes);let request_id=walletRequests.get(intent);if(!request_id){request_id=crypto.randomUUID();walletRequests.set(intent,request_id)}walletBusy.add(id);try{await featureAPI('admin/wallet/change',{...changes,wallet_password,request_id});walletRequests.delete(intent);await refresh(true);alert('تم تسجيل التعديل وتحديث محفظة الطيار.')}catch(e){if($('wallet-status-'+id))$('wallet-status-'+id).textContent=e.message}finally{walletBusy.delete(id)}}
let archiveOrderId=null,archiveMessages=[],archiveAfter=0,archiveHasMore=false,archiveLoading=false,archiveSearch='';
let selectedLedgerDay=null;
function ledgerOrders(day){return (state.orders||[]).filter(o=>cairoTripDate(o.created_at)===day)}
function ledgerMoney(orders,field,predicate=()=>true){return orders.filter(predicate).reduce((sum,o)=>sum+Number(o[field]||0),0)}
function ledgerCurrency(value){return new Intl.NumberFormat('ar-EG',{minimumFractionDigits:2,maximumFractionDigits:2}).format(Number(value)||0)+' جنيه'}
function openDailyOrder(id){const o=state.orders.find(x=>x.id===id);if(!o)return;closeDriverDialog('driver-trip-dialog');let dialog=document.createElement('dialog');dialog.id='driver-trip-dialog';dialog.className='admin-trip-dialog';dialog.innerHTML=`<div class="admin-trip-dialog-head"><strong>تفاصيل الطلب #${displayOrderNumber(o)}</strong><button class="secondary" onclick="closeDriverDialog('driver-trip-dialog')">إغلاق ✕</button></div><div class="admin-trip-dialog-body"><button class="driver-chat-open" onclick="openDriverChat(${o.id})">💬 عرض الرسائل (${Number(state.chat_counts?.[String(o.id)]||0)})</button>${tripDetails(o,'admin')}</div>`;document.body.append(dialog);dialog.addEventListener('close',()=>dialog.remove());dialog.showModal()}
const shopChannels={cash:'كاش',visa:'فيزا',instapay:'إنستا باي',wallet:'محفظة إلكترونية',other:'أخرى',unknown:'تحويل غير محدد'};
function shopChannel(o){return o.payment==='cash'?'cash':o.payment_channel||'unknown'}
const shopPaymentTypes={cash:'كاش',electronic:'دفع إلكتروني'};
function shopPaymentType(o){return o.payment==='cash'?'cash':'electronic'}
function orderPaymentText(o){
  const method=shopChannels[shopChannel(o)];
  return o.payment==='cash'?'كاش':'دفع إلكتروني · '+(method||shopChannels.unknown);
}
let shopPayment='';
let shopMonth='', shopQuery='', shopChoice=0, shopFilter='', shopLimit=40;
const shopGroups={delivered:'تم التسليم',cancelled:'ملغي',returned:'مرتجع',active:'جاري'};
const shopMoney=new Intl.NumberFormat('ar-EG',{style:'currency',currency:'EGP'});
const shopDate=new Intl.DateTimeFormat('en-GB',{timeZone:'Africa/Cairo',year:'numeric',month:'2-digit'});
function shopMonthKey(date){
  const [month,year]=shopDate.format(date).split('/');
  return year+'-'+month;
}
function shopReport(merchants,orders,month){
  const shops=new Map();
  function create(id,name){
    const shop={id,name,entries:[],sales:0,counts:{delivered:0,cancelled:0,returned:0,active:0}};
    shops.set(id,shop);
    return shop;
  }
  for(const m of merchants)if(!m.deleted)create(m.id,m.name);
  const names=new Map(merchants.map(m=>[m.id,m.name]));
  for(const order of orders){
    if(!order.shop_cents||shopMonthKey(new Date(order.created_at))!==month)continue;
    const group=['delivered','cancelled','returned'].includes(order.status)?order.status:'active';
    for(const [key,cents] of Object.entries(order.shop_cents)){
      const id=Number(key),shop=shops.get(id)||create(id,names.get(id)||('محل رقم '+id));
      shop.entries.push({order,cents,group});
      shop.counts[group]++;
      if(group==='delivered')shop.sales+=cents;
    }
  }
  return [...shops.values()].sort((a,b)=>b.sales-a.sales||b.entries.length-a.entries.length||a.name.localeCompare(b.name,'ar'));
}
function changeShopMonth(value){
  shopPayment='';shopMonth=value;shopLimit=40;shopFilter='';render();
}
function chooseShop(id){
  shopPayment='';shopChoice=id;shopLimit=40;shopFilter='';render();
  document.getElementById('shop-report')?.scrollIntoView({block:'start'});
}
function adminShopLedger(){
  const current=shopMonthKey(new Date()),month=shopMonth||current;
  const shops=shopReport(state.merchants,state.orders,month);
  const shop=shops.find(s=>s.id===shopChoice);
  const title=new Date(month+'-15').toLocaleDateString('ar-EG',{month:'long',year:'numeric',timeZone:'Africa/Cairo'});
  const cash=c=>shopMoney.format(c/100);
  const counts=s=>Object.entries(shopGroups).map(([k,label])=>`<span>${label} <b>${s.counts[k]}</b></span>`).join('');
  const summary=s=>`<div class="sl-head"><strong>${esc(s.name)} <small>· #${s.id}</small></strong><b>${cash(s.sales)}</b></div><div class="sl-line"><strong>${s.entries.length} طلب</strong>${counts(s)}</div>`;
  const header=`<style>
    #shop-report{display:grid;gap:14px;min-width:0;scroll-margin-top:82px}
    #shop-report .sl-head,#shop-report .sl-line{display:flex;flex-wrap:wrap;align-items:center;gap:10px 18px}
    #shop-report .sl-head{justify-content:space-between;font-size:17px;overflow-wrap:anywhere}
    #shop-report .sl-head>b{color:#11734c}
    #shop-report .sl-line{margin:12px 0;color:#526071;font-size:14px}
    #shop-report .sl-line span{background:#f4f6f9;padding:5px 9px;border-radius:9px}
    #shop-report .card{margin:0;min-width:0}
    #shop-report input,#shop-report select{max-width:100%;min-width:0}
    #shop-report button{width:auto}
    #shop-report [hidden]{display:none!important}
  </style><div id="shop-report"><section class="card">
    <div class="sl-head"><strong>${title}</strong><b>${cash(shop?shop.sales:shops.reduce((n,s)=>n+s.sales,0))}</b></div>
    <p>${shop?'مبيعات '+esc(shop.name):'مبيعات كل المحلات'} · قيمة الأصناف المسلّمة فقط، بدون التوصيل والتنقل.</p>
    <div class="sl-line"><label>شهر إنشاء الطلب <input type="month" min="2000-01" max="${current}" value="${month}" onchange="if(this.validity.valid)changeShopMonth(this.value)"></label>
    <button class="secondary" onclick="changeShopMonth('')">الشهر الحالي</button>
    ${shopChoice?'<button onclick="chooseShop(0)">كل المحلات</button>':''}</div></section>`;
  if(!shop){
    const q=normalizeAdminOrderSearch(shopQuery);
    return header+`<input type="search" aria-label="بحث باسم المحل" placeholder="ابحث باسم المحل أو رقمه" data-admin-filter value="${esc(shopQuery)}" oninput="shopQuery=this.value;filterShopList()">
      ${shops.map(s=>`<article class="card" data-shop="${esc(normalizeAdminOrderSearch(s.name+' '+s.id))}" ${normalizeAdminOrderSearch(s.name+' '+s.id).includes(q)?'':'hidden'}>${summary(s)}<button onclick="chooseShop(${s.id})">كشف الطلبات</button></article>`).join('')}
      <p id="shop-empty" ${shops.some(s=>normalizeAdminOrderSearch(s.name+' '+s.id).includes(q))?'hidden':''}>مفيش محل مطابق.</p></div>`;
  }
  const list=shop.entries.filter(e=>(!shopFilter||e.group===shopFilter)&&(!shopPayment||shopPaymentType(e.order)===shopPayment));
  const breakdown=Object.entries(shopPaymentTypes).map(([key,label])=>{
    const paid=shop.entries.filter(e=>e.group==='delivered'&&shopPaymentType(e.order)===key);
    return paid.length? `<span>${label} · ${paid.length} طلب · <b>${cash(paid.reduce((n,e)=>n+e.cents,0))}</b></span>`:'';
  }).join('');
  return header+`<section class="card">${summary(shop)}
    <div class="sl-line">${breakdown}</div>
    <label>طريقة الدفع<select onchange="shopPayment=this.value;shopLimit=40;render()"><option value="">كل الطرق</option>
    ${Object.entries(shopPaymentTypes).map(([k,v])=>`<option value="${k}" ${shopPayment===k?'selected':''}>${v}</option>`).join('')}</select></label>
    <label>الحالة<select onchange="shopFilter=this.value;shopLimit=40;render()"><option value="">كل الطلبات</option>
    ${Object.entries(shopGroups).map(([key,label])=>`<option value="${key}" ${shopFilter===key?'selected':''}>${label}</option>`).join('')}</select></label></section>
    ${list.slice(0,shopLimit).map(({order:o,cents})=>`<article class="card">
    <div class="sl-head"><strong>طلب #${displayOrderNumber(o)}</strong><span>أصناف المحل · ${cash(cents)}</span></div>
    <div class="sl-line"><span>${esc(orderStatusLabel(o))}</span><span>${esc(orderPaymentText(o))}</span>${esc(adminOrderDateText(o.created_at))}</div>
    ${adminCancelReason(o)}<button class="secondary" onclick="adminPage='admin-orders';openTrip(${Number(o.id)})">تفاصيل الطلب بالكامل</button></article>`).join('')||'<p>مفيش طلبات بالاختيار ده.</p>'}
    ${list.length>shopLimit?'<button onclick="shopLimit+=40;render()">عرض المزيد</button>':''}</div>`;
}
function filterShopList(){
  const q=normalizeAdminOrderSearch(shopQuery);
  let found=false;
  for(const card of document.querySelectorAll('#shop-report [data-shop]')){
    card.hidden=!card.dataset.shop.includes(q);
    if(!card.hidden)found=true;
  }
  document.getElementById('shop-empty').hidden=found;
}

function adminDailyLedger(){const today=new Intl.DateTimeFormat('en-GB',{timeZone:'Africa/Cairo',year:'numeric',month:'2-digit',day:'2-digit'}).formatToParts(new Date()),part=k=>today.find(x=>x.type===k)?.value||'',todayKey=`${part('year')}-${part('month')}-${part('day')}`,days=[...new Set([todayKey,...(state.orders||[]).map(o=>cairoTripDate(o.created_at))])].sort().reverse(),day=selectedLedgerDay&&days.includes(selectedLedgerDay)?selectedLedgerDay:todayKey,orders=ledgerOrders(day),completed=orders.filter(o=>o.status==='delivered'),commission=ledgerMoney(completed,'commission_cents')/100,commissionDue=ledgerMoney(completed,'commission_cents',o=>!o.commission_settled)/100,driverEarnings=ledgerMoney(completed,'driver_earning_cents')/100,driverDue=ledgerMoney(completed,'driver_earning_cents',o=>!o.driver_earning_paid)/100,cashDue=ledgerMoney(completed,'total',o=>o.payment==='cash'&&o.cash_collected&&!o.cash_settled),customerIds=[...new Set(orders.map(o=>o.user_id))],driverIds=[...new Set(orders.map(o=>o.driver_id).filter(Boolean))];const stat=(title,value,detail)=>`<article class="ledger-stat"><span>${title}</span><strong>${value}</strong><small>${detail}</small></article>`;return `<div class="ledger-page"><div class="ledger-heading"><div><span class="ledger-eyebrow">تقارير التشغيل</span><h2>حركة الأيام</h2><p>اختار يومًا لعرض الطلبات والحسابات الخاصة به.</p></div><span class="ledger-day-count">${days.length} يوم</span></div><div class="ledger-days">${days.map(d=>{let all=ledgerOrders(d),done=all.filter(o=>o.status==='delivered');return `<button class="ledger-day ${day===d?'active':''}" data-staff-read onclick="selectedLedgerDay='${d}';render()"><span>${d===todayKey?'اليوم · ':''}${esc(new Date(d+'T12:00:00Z').toLocaleDateString('ar-EG',{timeZone:'Africa/Cairo',weekday:'long',day:'numeric',month:'long',year:'numeric'}))}</span><strong>${all.length} طلب</strong><small>${done.length} مكتمل · حصة ولعه ${ledgerCurrency(ledgerMoney(done,'commission_cents')/100)}</small></button>`}).join('')}</div><section class="card ledger-detail"><div class="section-heading"><h2>تفاصيل ${esc(day)}</h2><span class="tag">${orders.length} طلب</span></div><p class="muted">الحسابات حسب يوم إنشاء الطلب بتوقيت مصر. «المتبقي» يعكس حالة التسوية الحالية لهذه الطلبات.</p><div class="ledger-stats">${stat('الطلبات',''+orders.length,`${completed.length} تم تسليمها · ${orders.length-completed.length} أخرى`)}${stat('قيمة الطلبات المكتملة',ledgerCurrency(ledgerMoney(completed,'total')),'لا تشمل الملغي والجاري')}${stat('حصة ولعه',ledgerCurrency(commission),`المتبقي من حصة ولعه ${ledgerCurrency(commissionDue)}`)}${stat('مستحق الطيارين',ledgerCurrency(driverEarnings),`المتبقي للصرف ${ledgerCurrency(driverDue)}`)}${stat('كاش عند الطيارين',ledgerCurrency(cashDue),'محصل ولم تسجل تسويته')}</div><div class="ledger-columns"><section><h3>العملاء · ${customerIds.length}</h3>${customerIds.map(id=>{let own=orders.filter(o=>o.user_id===id),done=own.filter(o=>o.status==='delivered');return `<details class="ledger-person"><summary><strong>${esc(own[0].customer)}</strong><span>${own.length} طلب · مكتمل ${done.length} · ${ledgerCurrency(ledgerMoney(done,'total'))}</span></summary>${dailyPersonCounter('customer',id,day,own,todayKey)}${own.map(o=>ledgerOrderButton(o)).join('')}</details>`}).join('')||'<p class="muted">لا توجد طلبات في هذا اليوم.</p>'}</section><section><h3>الطيارون · ${driverIds.length}</h3>${driverIds.map(id=>{let own=orders.filter(o=>o.driver_id===id),done=own.filter(o=>o.status==='delivered'),driver=state.drivers.find(d=>d.id===id),km=(state.daily_distances||[]).find(x=>x.driver_id===id&&x.day===day)?.meters||0;return `<details class="ledger-person"><summary><strong>${esc(driver?.name||own[0].driver_name||'طيار سابق')}</strong><span>${own.length} طلب · حصة ولعه ${ledgerCurrency(ledgerMoney(done,'commission_cents')/100)} · مستحق ${ledgerCurrency(ledgerMoney(done,'driver_earning_cents')/100)}</span></summary>${dailyPersonCounter('driver',id,day,own,todayKey)}<p class="muted">المتبقي للصرف ${ledgerCurrency(ledgerMoney(done,'driver_earning_cents',o=>!o.driver_earning_paid)/100)} · كاش لم يُسوَّ ${ledgerCurrency(ledgerMoney(done,'total',o=>o.payment==='cash'&&o.cash_collected&&!o.cash_settled))} · GPS ${(Number(km)/1000).toFixed(2)} كم</p>${own.map(o=>ledgerOrderButton(o)).join('')}</details>`}).join('')||'<p class="muted">لا توجد مشاوير مسندة في هذا اليوم.</p>'}</section></div></section></div>`}
function dailyPersonCounter(role,id,day,orders,today){const reset=(state.daily_resets||[]).find(r=>r.person_type===role&&r.person_id===id&&r.day===day),since=reset?orders.filter(o=>String(o.created_at)>reset.at):orders;return `<div class="daily-counter"><span>عداد اليوم: <strong>${since.length}</strong> طلب${reset?` · آخر تصفير ${esc(new Date(reset.at).toLocaleTimeString('ar-EG',{timeZone:'Africa/Cairo'}))}`:''}</span>${day===today?`<button class="secondary" onclick="resetDailyPerson('${role}',${id},'${day}')">تصفير عدد الطلبات فقط</button>${role==='driver'?`<button onclick="openAdminPage('admin-wallets')">تسوية محفظة الطيار وتصفير المبالغ</button>`:''}`:''}</div>`}
async function resetDailyPerson(role,id,day){if(!await window.appConfirm('تصفير عداد اليوم لهذا الحساب؟ ستبقى الطلبات والتسويات محفوظة في السجل.'))return;try{await featureAPI('admin/daily/reset',{person_type:role,person_id:id,day});await refresh()}catch(e){alert(e.message)}}
let activityFrom='',activityTo='',activityLoaded=false,activityData={orders:[],events:[],settlements:[],resets:[],rewards:[]},activitySearch='',activityOffset=0,activityHasMore=false;
function activityDefaultDates(){if(activityFrom&&activityTo)return;let parts=new Intl.DateTimeFormat('en-GB',{timeZone:'Africa/Cairo',year:'numeric',month:'2-digit',day:'2-digit'}).formatToParts(new Date()),part=k=>parts.find(x=>x.type===k)?.value||'';activityTo=`${part('year')}-${part('month')}-${part('day')}`;activityFrom=`${part('year')}-${part('month')}-01`}
async function loadAdminActivity(more=false){activityDefaultDates();if(!more){activityOffset=0;activityData={orders:[],events:[],settlements:[],resets:[],rewards:[]}}const box=$('activity-status');if(box)box.textContent='جارٍ تحميل الحركات…';try{let data=await featureAPI('admin/activity',{from:activityFrom,to:activityTo,offset:activityOffset});for(let key of ['orders','events','settlements','resets','rewards'])activityData[key].push(...(data[key]||[]));activityHasMore=!!data.has_more;activityOffset+=1000;activityLoaded=true;render()}catch(e){if($('activity-status'))$('activity-status').textContent=e.message}}
function activityNameKey(value){return String(value||'').normalize('NFKC').toLowerCase().replace(/[\u064B-\u065F\u0670ـ]/g,'').replace(/[أإآٱ]/g,'ا').replace(/ى/g,'ي').replace(/ة/g,'ه').replace(/\s+/g,' ').trim()}
function updateActivitySearch(value){activitySearch=value;const input=$('activity-search'),cursor=input?.selectionStart;render();const next=$('activity-search');if(next){next.focus();try{next.setSelectionRange(cursor,cursor)}catch{}}}
function adminActivityPage(){activityDefaultDates();const settlementLabels={adjust:'تعديل الرصيد',discipline:'خصم تأديبي',cash:'استلام الكاش والمديونية',pay:'صرف مستحقات الطيار',settle:'تسوية وتصفير',identity:'تعديل بريد الطيار'},rows=[...activityData.orders.map(o=>({day:cairoTripDate(o.at),at:o.at,kind:'order',name:o.customer+' · '+(o.driver_name||'لم يُسند'),title:'طلب #'+o.id+' · '+(status[o.status]||o.status),detail:ledgerCurrency(o.total),id:o.id})),...activityData.events.map(x=>({day:cairoTripDate(x.at),at:x.at,kind:'event',name:x.customer+' · '+(x.driver_name||'لم يُسند'),title:x.action,detail:'طلب #'+x.order_id,id:x.order_id})),...activityData.settlements.map(x=>{let d={};try{d=JSON.parse(x.details)}catch{}return {day:cairoTripDate(x.at),at:x.at,kind:'money',name:x.driver_name,title:settlementLabels[x.action]||x.action,detail:`${d.intent?.reason||''} · مستحق ${ledgerCurrency(d.before?.balance)} ← ${ledgerCurrency(d.after?.balance)} · حصة ولعه ${ledgerCurrency(d.before?.commission_due)} ← ${ledgerCurrency(d.after?.commission_due)} · عهدة الكاش ${ledgerCurrency(d.before?.cash_due)} ← ${ledgerCurrency(d.after?.cash_due)}`}}),...activityData.resets.map(x=>({day:cairoTripDate(x.at),at:x.at,kind:'reset',name:x.name||'#'+x.person_id,title:'تصفير عدد طلبات '+(x.person_type==='driver'?'الطيار':'العميل'),detail:'يوم '+x.day+' · المعاملات المالية محفوظة'})),...activityData.rewards.map(x=>({day:cairoTripDate(x.at),at:x.at,kind:'reward',name:x.name,title:x.kind==='bonus'?'بونص طيار':'خصم عميل',detail:ledgerCurrency(x.amount_cents/100)}))].filter(x=>!activitySearch.trim()||[x.name,x.title,x.detail,x.id].some(v=>activityNameKey(v).includes(activityNameKey(activitySearch)))).sort((a,b)=>String(b.at).localeCompare(String(a.at))),days=[...new Set(rows.map(r=>r.day))],label={order:'طلب',event:'حركة طلب',money:'معاملة مالية',reset:'تصفير عداد',reward:'مكافأة'},icon={order:'▤',event:'↗',money:'ج',reset:'↺',reward:'★'};return `<section class="activity-page"><div class="admin-section-intro"><span>أرشيف العمليات</span><h2>حركة الصرف والسجل</h2><p>كل يوم مستقل بحركاته؛ التسويات والتصفير لا يحذفان الطلبات أو تاريخ المعاملات.</p></div><div class="activity-summary"><article><span>حركات معروضة</span><strong>${rows.length}</strong><small>حسب الفترة والبحث</small></article><article><span>معاملات مالية</span><strong>${rows.filter(r=>r.kind==='money').length}</strong><small>صرف وتسويات وتعديل</small></article><article><span>أيام بها حركة</span><strong>${days.length}</strong><small>افتح يومًا لمراجعة تفاصيله</small></article></div><div class="card activity-filter"><label>من يوم<input id="activity-from" type="date" value="${esc(activityFrom)}"></label><label>إلى يوم<input id="activity-to" type="date" value="${esc(activityTo)}"></label><button onclick="activityFrom=$('activity-from').value;activityTo=$('activity-to').value;loadAdminActivity()">عرض الفترة</button><form class="activity-query activity-search-form" onsubmit="event.preventDefault();activitySearch=this.querySelector('input').value;render()"><label for="activity-search">بحث عن طيار أو عميل أو عملية</label><div class="activity-search-field"><input id="activity-search" type="search" oninput="updateActivitySearch(this.value)" list="activity-driver-names" value="${esc(activitySearch)}" placeholder="اسم الطيار، رقم الطلب أو نوع العملية…"><datalist id="activity-driver-names">${(state.drivers||[]).map(d=>`<option value="${esc(d.name)}"></option>`).join('')}</datalist><button type="submit" data-staff-read aria-label="بحث في الحركات"><svg viewBox="0 0 24 24" width="20" height="20" fill="none" stroke="currentColor" stroke-width="2" aria-hidden="true"><circle cx="10.5" cy="10.5" r="6.5"/><path d="m16 16 5 5"/></svg><span>بحث</span></button></div></form></div><p id="activity-status" role="status" class="activity-status">${activityLoaded?`${rows.length} حركة في النتائج`:'اختر الفترة لعرض الحركات'}</p>${days.map(day=>{let dayRows=rows.filter(r=>r.day===day);return `<details class="activity-day"><summary><span class="activity-day-icon">◷</span><span class="activity-day-title"><strong>${esc(new Date(day+'T12:00:00Z').toLocaleDateString('ar-EG',{timeZone:'Africa/Cairo',weekday:'long',day:'numeric',month:'long',year:'numeric'}))}</strong><small>${dayRows.filter(r=>r.kind==='money').length} معاملة مالية · ${dayRows.filter(r=>r.kind==='order').length} طلب</small></span><b>${dayRows.length} حركة</b><span class="activity-chevron">⌄</span></summary><div>${dayRows.map(r=>`<article class="activity-row ${r.kind}"><span class="activity-symbol">${icon[r.kind]}</span><div><span class="activity-type">${label[r.kind]}</span><strong>${esc(r.title)}</strong><p>${esc(r.name)}</p><small>${esc(r.detail)} · ${esc(new Date(r.at).toLocaleTimeString('ar-EG',{timeZone:'Africa/Cairo',hour:'numeric',minute:'2-digit'}))}</small></div>${r.id?`<button onclick="openDailyOrder(${r.id})">تفاصيل الطلب ↗</button>`:''}</article>`).join('')}</div></details>`}).join('')||'<div class="card empty">لا توجد حركات مطابقة في الفترة المحددة. جرّب توسيع تاريخ البداية والنهاية لعرض حركات الطيار الأقدم.</div>'}${activityHasMore?'<button class="activity-more" onclick="loadAdminActivity(true)">عرض حركات أقدم في الفترة</button>':''}</section>`}
function ledgerOrderButton(o){return `<button class="ledger-order" onclick="openDailyOrder(${o.id})"><strong>#${displayOrderNumber(o)} · ${esc(orderStatusLabel(o))}</strong><span>${esc(o.customer)} · ${money(o.total)} · ${esc(new Date(o.created_at).toLocaleTimeString('ar-EG',{timeZone:'Africa/Cairo',hour:'numeric',minute:'2-digit'}))}</span><b>التفاصيل والرسائل ←</b></button>`}
function adminChatThreadRows(){let q=archiveSearch.trim().toLowerCase(),threads=(state.chat_threads||[]).filter(t=>!q||[t.order_id,t.customer,t.driver_name].some(v=>String(v||'').toLowerCase().includes(q)));return threads.map(t=>`<button class="card ${archiveOrderId===t.order_id?'on':''}" style="display:block;width:100%;text-align:right;margin:8px 0" onclick="openArchivedChat(${t.order_id})"><strong>طلب #${t.order_id} · ${esc(t.customer)} ↔ ${esc(t.driver_name||'طيار سابق')}</strong><p>${t.message_count} رسالة · ${esc(status[t.status]||t.status)} · ${esc(t.last_at||'')}</p></button>`).join('')||'<p class="muted">لا توجد محادثات مسجلة بهذا البحث.</p>'}
function adminChatArchive(){return `<section class="card"><h2>شات العميل مع الطيار</h2><p>تظهر هنا المحادثات المحفوظة، بما فيها الطلبات المنتهية. هذه الصفحة للمسؤول فقط.</p><label>ابحث باسم العميل أو الطيار أو رقم الطلب<input id="archive-search" value="${esc(archiveSearch)}" oninput="archiveSearch=this.value;$('chat-thread-list').innerHTML=adminChatThreadRows()"></label><div id="chat-thread-list">${adminChatThreadRows()}</div><h3>${archiveOrderId?'محادثة الطلب #'+archiveOrderId:'اختار محادثة لعرض الرسائل'}</h3><div id="archive-messages" class="admin-chat-stream" role="log" aria-label="محادثة العميل والطيار">${archivedChatHTML()}</div><p id="archive-status" role="status"></p><button id="archive-more" onclick="loadArchivedChat()" ${archiveHasMore?'':'hidden'}>عرض الرسائل التالية</button>${archiveOrderId?`<button onclick="openArchivedChat(${archiveOrderId})">تحديث المحادثة</button>`:''}</section>`}

function archivedChatHTML(){return archiveMessages.map(m=>`<article class="admin-message ${m.sender_role==='driver'?'from-driver':'from-customer'}"><span class="chat-author">${m.sender_role==='driver'?'🛵 الطيار':'👤 العميل'} · ${esc(m.sender_name)}</span><p>${esc(m.body)}</p><time datetime="${esc(m.at)}">${esc(new Date(m.at).toLocaleString('ar-EG',{timeZone:'Africa/Cairo',dateStyle:'short',timeStyle:'short'}))}</time></article>`).join('')||'<p class="muted">لا توجد رسائل محفوظة لهذا الطلب.</p>'}
async function openArchivedChat(id){archiveOrderId=id||null;archiveMessages=[];archiveAfter=0;archiveHasMore=false;if(!id){render();return}render();await loadArchivedChat()}
async function loadArchivedChat(){if(!archiveOrderId||archiveLoading)return;archiveLoading=true;const order_id=archiveOrderId;try{const result=await featureAPI('admin/chat/archive',{order_id,after_id:archiveAfter});if(order_id!==archiveOrderId)return;archiveMessages.push(...result.messages);archiveAfter=result.next_id;archiveHasMore=result.has_more;if($('archive-messages'))$('archive-messages').innerHTML=archivedChatHTML();if($('archive-more'))$('archive-more').hidden=!archiveHasMore;if($('archive-status'))$('archive-status').textContent=archiveMessages.length?'تم تحميل المحادثة المحفوظة':'لا توجد رسائل لهذا الطلب'}catch(e){if($('archive-status'))$('archive-status').textContent=e.message}finally{archiveLoading=false}}

async function openAdminPage(id,category=''){if(Array.isArray(state.staff_permissions)&&!state.staff_permissions.includes(id))return;if(['admin-wallets','admin-cash'].includes(adminPage)||['admin-wallets','admin-cash'].includes(id)){state.wallet_unlocked=false;state.driver_wallets={};try{await featureAPI('admin/wallet/lock',{})}catch(e){alert(e.message)}}selectedAdminMerchantId=null;if(id==='admin-store-groups'&&adminPage!==id)editingStoreGroupId=0;if(id==='admin-products'){adminProductCategory=category;adminProductQuery='';adminProductLimit=40;adminProductTrash=false}adminPage=id;render();if(adminNeedsProducts()&&state.admin_products_loaded===false)await refresh(true);if(id==='admin-chat-archive'){let latest=state.chat_threads?.[0];if(latest)await openArchivedChat(latest.order_id)}if(id==='admin-activity'&&!activityLoaded)await loadAdminActivity()}

function clearPrivateSessionData(){shopMonth=shopQuery=shopFilter='';shopChoice=0;shopLimit=40;bannerDraft=null;chatSeenIds.clear();chatUnread.clear();pushBoundSession='';document.getElementById('incoming-chat-toast')?.remove();selectedDriverId=null;driverTripDate='';closeDriverDialog('driver-chat-dialog');closeDriverDialog('driver-trip-dialog');closeShiftCamera();archiveOrderId=null;archiveMessages=[];archiveAfter=0;archiveHasMore=false;walletRequests.clear();walletBusy.clear()}

function orderArchivePanel(o){if(archiveOrderId!==o.id)return '';return `<section class="order-archive-box"><div class="order-archive-heading"><div><span>المحادثة المحفوظة</span><h3>سجل الشات · طلب #${displayOrderNumber(o)}</h3></div><button class="secondary" onclick="archiveOrderId=null;render()" aria-label="إغلاق سجل الشات">إغلاق</button></div><p class="muted">كل رسائل العميل والطيار محفوظة هنا، حتى بعد انتهاء الطلب.</p><div id="archive-messages" class="order-archive-stream admin-chat-stream">${archivedChatHTML()}</div><p id="archive-status" role="status"></p><div class="row"><button id="archive-more" onclick="loadArchivedChat()" ${archiveHasMore?'':'hidden'}>رسائل أقدم / التالية</button><button class="secondary" onclick="openArchivedChat(${o.id})">تحديث الشات</button></div></section>`}
async function openOrderArchive(id){adminPage='admin-orders';selectedTripId=id;await openArchivedChat(id);document.querySelector('.order-archive-box')?.scrollIntoView({behavior:'smooth',block:'center'})}

let shiftCameraStream=null,shiftCameraGeneration=0,shiftPhoto='',shiftSaving=false;
function shiftTime(value){
  return esc(new Date(value).toLocaleString('ar-EG',{timeZone:'Africa/Cairo',weekday:'long',hour:'2-digit',minute:'2-digit'}))
}
let chosenShiftHours=null;
function shiftExtensionButton(){
  const option=state.shift_extension;
  if(!option)return '';
  const label=option.hours===4?'٤ ساعات':'ساعتين';
  return `<p>التمديد مرة واحدة من ميعاد انتهاء الشيفت الأصلي. بعده راحة ${option.rest_hours===6?'٦':'٨'} ساعات.</p>
    <button onclick="extendDriverShift(${option.shift_id})">تمديد ${label} حتى ${shiftTime(option.ends_at)}</button>`;
}
async function extendDriverShift(id){
  const option=state.shift_extension;
  if(!option||option.shift_id!==id)return;
  if(!await window.appConfirm('هيخلص شيفتك '+shiftTime(option.ends_at)+' بتوقيت مصر. التمديد متاح مرة واحدة.',{title:'تمديد الشيفت',confirmText:'تأكيد التمديد'}))return;
  try{
    await featureAPI('driver/shift/extend',{shift_id:id,hours:option.hours});
    driverView='trips';
  }catch(e){alert(e.message)}
  await refresh(true)
}
function driverShiftPanel(required=false){
  const shift=state.driver_shift&&!state.shift_required?state.driver_shift:null;
  if(!shift && state.next_shift_at)return `<section class="card shift-card">
    ${driverPageTitle('clock','انتهى الشيفت','استقبال الطلبات الجديدة متوقف')}
    <p>تقدر تبدأ شيفت جديد من <strong>${shiftTime(state.next_shift_at)}</strong> بتوقيت مصر.</p>
    ${shiftExtensionButton()}
    <button class="secondary" onclick="refresh()">تحديث الحالة</button></section>`;
  return `<section class="card shift-card">${driverPageTitle('clock',required?'ابدأ يومك مع ولعه':'الشيفت',shift?'شيفتك نشط الآن':'اختار مدة الشيفت، وبعدها صوّر وشك لبدء العمل')}${shift?`<p>شيفت ${shift.duration_hours===8?'٨ ساعات':'١٢ ساعة'} · من ${shiftTime(shift.started_at)} حتى ${shiftTime(shift.ends_at)}</p>
    ${shift.extra_hours?'<p>تم تمديد الشيفت '+(shift.extra_hours===4?'٤ ساعات':'ساعتين')+'</p>':shiftExtensionButton()}
    <p>الشيفت التالي من ${shiftTime(state.next_shift_at)} بتوقيت مصر.</p>`:''}<div class="driver-shift-steps"><div class="driver-shift-step"><span>${driverIcon('camera')}</span><div><strong>صورة بداية الشيفت</strong><p>${shift?'تم حفظ الصورة للمراجعة لدى الإدارة.':'التقط صورة واضحة لوجهك عند بدء الشيفت.'}</p></div></div><div class="driver-shift-step"><span>${driverIcon('clock')}</span><div><strong>صورة المتابعة بعد ٦ ساعات</strong><p>${shift?.second_photo_at?'تم حفظ صورة المتابعة.':state.shift_second_required?'حان موعد صورة المتابعة. التقطها الآن.':'سنذكّرك بموعد الصورة أثناء الشيفت.'}</p></div></div></div><p class="muted">بعد حفظ الصورة، يمكنك متابعة العمل أثناء مراجعتها من الإدارة.</p>${shift?`${state.shift_second_required?`<button onclick="openShiftCamera(true)">${driverIcon('camera')} التقاط صورة المتابعة</button>`:''}`:`<p>شيفت ٨ ساعات له تمديد ٤ ساعات وراحة ٦ ساعات. شيفت ١٢ ساعة له تمديد ساعتين وراحة ٨ ساعات. الراحة بتبدأ من نهاية الشيفت بعد أي تمديد.</p>
  <div style="display:flex;gap:10px">
    <button onclick="startShiftCamera(8)">تصوير وبدء ٨ ساعات</button>
    <button onclick="startShiftCamera(12)">تصوير وبدء ١٢ ساعة</button>
  </div>`}</section>`}
function startShiftCamera(hours){chosenShiftHours=hours;openShiftCamera()}
function closeShiftCamera(){shiftCameraGeneration++;shiftCameraStream?.getTracks().forEach(t=>t.stop());shiftCameraStream=null;shiftPhoto='';document.getElementById('shift-camera-dialog')?.remove()}
let secondShiftPhoto=false;
async function openShiftCamera(second=false){secondShiftPhoto=second;closeShiftCamera();const generation=shiftCameraGeneration;const dialog=document.createElement('dialog');dialog.id='shift-camera-dialog';dialog.className='shift-camera-dialog';dialog.innerHTML=`<h2>${second?'صورة منتصف الشيفت':'صورة بداية الشيفت'}</h2><p>اسمح بالكاميرا وخلّي وجهك واضحًا داخل الصورة.</p><video id="shift-camera-video" autoplay playsinline muted></video><img id="shift-camera-preview" class="shift-selfie" alt="صورة بداية الشيفت" hidden><p id="shift-camera-status" role="status">جاري طلب السماح بالكاميرا…</p><button id="shift-capture" onclick="captureShiftPhoto()" disabled>التقاط صورة الوجه</button><button id="shift-save" onclick="saveDriverShift()" hidden>تأكيد الصورة وبدء الشيفت</button><button id="shift-retry" onclick="openShiftCamera(secondShiftPhoto)" hidden>إعادة التصوير / طلب السماح</button><button class="secondary" onclick="closeShiftCamera()">إلغاء</button>`;dialog.addEventListener('cancel',e=>{e.preventDefault();closeShiftCamera()});document.body.append(dialog);dialog.showModal();try{if(!navigator.mediaDevices?.getUserMedia)throw Error('الكاميرا غير متاحة هنا. استخدم تطبيق الطيار الجديد أو Chrome.');const stream=await navigator.mediaDevices.getUserMedia({audio:false,video:{facingMode:'user',width:{ideal:720},height:{ideal:720}}});if(generation!==shiftCameraGeneration||!dialog.isConnected){stream.getTracks().forEach(t=>t.stop());return}shiftCameraStream=stream;$('shift-camera-video').srcObject=stream;await $('shift-camera-video').play();$('shift-capture').disabled=false;$('shift-camera-status').textContent='الكاميرا جاهزة. التقط صورة وجهك.'}catch(e){if(generation!==shiftCameraGeneration)return;$('shift-camera-status').textContent=e.name==='NotAllowedError'?'لم يتم السماح بالكاميرا. اضغط إعادة المحاولة واختر السماح عند ظهور الطلب.':e.message;$('shift-retry').hidden=false}}
function captureShiftPhoto(){const video=$('shift-camera-video');if(!video?.videoWidth)return;const canvas=document.createElement('canvas');const scale=Math.min(1,720/video.videoWidth);canvas.width=Math.round(video.videoWidth*scale);canvas.height=Math.round(video.videoHeight*scale);canvas.getContext('2d').drawImage(video,0,0,canvas.width,canvas.height);shiftPhoto=canvas.toDataURL('image/jpeg',.8);$('shift-camera-preview').src=shiftPhoto;$('shift-camera-preview').hidden=false;video.hidden=true;$('shift-capture').hidden=true;$('shift-save').hidden=false;$('shift-retry').hidden=false;shiftCameraStream?.getTracks().forEach(t=>t.stop());shiftCameraStream=null;$('shift-camera-status').textContent='راجع الصورة، ثم أكد بدء الشيفت.'}
async function saveDriverShift(){if(shiftSaving||!shiftPhoto)return;shiftSaving=true;$('shift-save').disabled=true;try{await featureAPI(secondShiftPhoto?'driver/shift/second':'driver/shift/start',{selfie:shiftPhoto,...(secondShiftPhoto?{}:{duration_hours:chosenShiftHours})});closeShiftCamera();driverView='trips';await refresh()}catch(e){if($('shift-camera-status'))$('shift-camera-status').textContent=e.message;if($('shift-save'))$('shift-save').disabled=false}finally{shiftSaving=false}}
async function endDriverShift(){if(!await window.appConfirm('هيتوقف استقبال الطلبات الجديدة ومشاركة موقعك، وهتبدأ فترة الراحة من دلوقتي ومش هتقدر تمدد الشيفت بعد إيقافه. متأكد؟',{title:'إيقاف العمل',confirmText:'إيقاف العمل',tone:'danger'}))return;try{await featureAPI('driver/shift/end',{});await refresh()}catch(e){alert(e.message)}}
let shiftReviewArchive=false;
function adminPaymentNumbers(){return `<section class="card admin-payment-card"><div class="admin-subheading"><span class="admin-section-symbol">${adminIcon('card')}</span><div><h3>بيانات التحويل للعملاء</h3><p>تظهر البيانات المحفوظة للعميل في صفحة التحويل.</p></div></div><div class="admin-payment-fields"><label for="s-wallet"><span class="admin-field-title">${adminIcon('wallet')} رقم المحفظة</span><input id="s-wallet" inputmode="tel" dir="ltr" value="${esc(state.settings.wallet||'')}" placeholder="01xxxxxxxxx"><small>رقم المحفظة التي تستقبل عليها التحويلات.</small></label><label for="s-instapay"><span class="admin-field-title">${adminIcon('card')} حساب إنستاباي</span><input id="s-instapay" dir="ltr" value="${esc(state.settings.instapay||'')}" placeholder="رقم الهاتف أو عنوان الحساب"><small>رقم أو عنوان حساب استقبال التحويلات.</small></label></div><p id="payment-number-status" role="status"></p><div class="admin-form-actions"><button onclick="savePaymentNumbers()">حفظ بيانات الدفع</button></div></section>`}
async function savePaymentNumbers(){const button=document.querySelector('#admin-workspace button[onclick="savePaymentNumbers()"]');if(button)button.disabled=true;try{await featureAPI('settings',{wallet:$('s-wallet').value.trim(),instapay:$('s-instapay').value.trim()});await refresh();const status=$('payment-number-status');if(status)status.textContent='تم حفظ الأرقام. تظهر للعميل في صفحة التحويل.'}catch(e){const status=$('payment-number-status');if(status)status.textContent=e.message}finally{if(button?.isConnected)button.disabled=false}}
function adminFeatured(){const people=state.featured_people||[],customers=people.filter(p=>p.role==='customer').sort((a,b)=>b.completed-a.completed),drivers=people.filter(p=>p.role==='driver').sort((a,b)=>b.featured-a.featured||b.average-a.average);const card=p=>`<article class="card"><strong>${esc(p.name)} ${p.featured?'⭐ مميز':''}</strong><p>${p.role==='customer'?'طلبات مكتملة: '+p.completed+' · ':''}تقييم ${p.average??'—'} / ٥ من ${p.rating_count} تقييم</p><button onclick="setFeatured(${p.id},${p.featured?0:1})">${p.featured?'إلغاء التمييز':'تمييز'}</button><label>${p.role==='driver'?'بونص للمحفظة':'خصم على الطلب النقدي القادم'}<input id="reward-${p.id}" type="number" min=".01" max="10000" step=".01" placeholder="المبلغ بالجنيه"></label>${p.role==='customer'?discountReasonField('reward-reason-'+p.id):''}<button onclick="giveFeaturedReward(${p.id},'${p.role==='driver'?'bonus':'discount'}')">إضافة</button></article>`;return `<section class="card"><h2>تقييمات العملاء · الأكثر طلبًا</h2><p>مرتبون بعدد الطلبات المسلّمة. يمكنك تمييز العميل وإضافة خصم له.</p><div class="admin-people-grid">${customers.map(card).join('')||adminEmptyPanel('award','لا توجد طلبات مكتملة بعد','يظهر العملاء هنا بعد اكتمال الطلبات.')}</div><h2>الطيارون المميزون</h2><p>الطيار المميز له أولوية في الطلبات من ٣٥ جنيهًا عند توافره، حتى لو كان أبعد.</p><div class="admin-people-grid">${drivers.map(card).join('')||adminEmptyPanel('drivers','لم تُضف طيارين بعد','أضف الطيارين من قسم الطيارين.')}</div></section>`}
let adminCustomerQuery='',adminCustomerLimit=0;
function discountReasonField(id, value=''){
  return `<label>سبب الخصم (اختياري)<input id="${id}" maxlength="120" placeholder="مثلاً خصم رأس السنة" value="${esc(value)}"></label>`;
}
function selectCustomerDiscount(id){
  const customer=state.customers.find(c=>c.id===id);
  const scope=$('customer-discount-scope-'+id).value;
  const prefix=$('customer-discount-frequency-'+id).value==='once'?'next_':'';
  const cents=Number(customer[prefix+scope+'_discount_cents']||0);
  $('customer-discount-amount-'+id).value=cents?cents/100:'';
  $('customer-discount-reason-'+id).value=customer[prefix+scope+'_discount_reason']||'';
}
function adminCustomerRows(){const q=adminCustomerQuery.trim().toLowerCase(),ranked=[...(state.customers||[])].sort((a,b)=>Number(b.completed_orders||0)-Number(a.completed_orders||0)||Number(b.total_orders||0)-Number(a.total_orders||0)||Number(b.id)-Number(a.id)),rank=new Map(ranked.map((c,i)=>[c.id,i+1])),threshold=Number(state.settings?.customer_tier_threshold||0),percent=Number(state.settings?.customer_tier_percent||0),items=ranked.filter(c=>!q||[c.name,c.phone,c.email,c.id].some(v=>String(v||'').toLowerCase().includes(q))).filter((c,i)=>!adminCustomerLimit||i<adminCustomerLimit);return items.map(c=>{const r=rank.get(c.id),eligible=threshold>0&&percent>0&&Number(c.completed_orders||0)>=Number(c.customer_tier_last_reward_orders||0)+threshold;return `<article class="card"><div class="admin-subheading"><span class="admin-section-symbol">${adminIcon('drivers')}</span><div><h3>${r<=10?'🏆 ':''}#${r} · ${esc(c.name||'بدون اسم')} · #${c.id}</h3><p>${r<=10?'ضمن أفضل ١٠ عملاء · ':r<=20?'ضمن أفضل ٢٠ عميل · ':''}${c.disabled?'الحساب موقوف':'الحساب نشط'} · ${Number(c.completed_orders||0)} طلب مكتمل من ${Number(c.total_orders||0)}${eligible?' · مكافأة خصم '+percent+'٪ متاحة للطلب التالي':''}${threshold>0?' · تقدم الدورة '+Math.min(Math.max(0,Number(c.completed_orders||0)-Number(c.customer_tier_last_reward_orders||0)),threshold)+'/'+threshold:''}</p></div></div><p>الهاتف: <b dir="ltr">${esc(c.phone||'—')}</b></p><p>البريد: <b dir="ltr">${esc(c.email||'غير مسجل')}</b></p><p class="pill">خصم مستمر: الشحن ${money(Number(c.shipping_discount_cents||0)/100)} · الطلب ${money(Number(c.order_discount_cents||0)/100)}</p><p class="pill">خصم للطلب القادم: الشحن ${money(Number(c.next_shipping_discount_cents||0)/100)} · الطلب ${money(Number(c.next_order_discount_cents||0)/100)}</p>${c.disabled?`<button onclick="manageCustomer(${c.id},'enable')">إعادة تفعيل الحساب</button>`:`<div class="row"><label>نوع الخصم<select id="customer-discount-scope-${c.id}" onchange="selectCustomerDiscount(${c.id})"><option value="shipping">رسوم الشحن</option><option value="order">إجمالي الطلب</option></select></label><label>متى يتطبق؟<select id="customer-discount-frequency-${c.id}" onchange="selectCustomerDiscount(${c.id})"><option value="recurring">في كل طلب</option><option value="once">الطلب القادم فقط</option></select></label><label>قيمة الخصم بالجنيه<input id="customer-discount-amount-${c.id}" value="${c.shipping_discount_cents?Number(c.shipping_discount_cents)/100:''}" type="number" min="0" max="10000" step=".01" placeholder="مثلاً 10"></label>${discountReasonField('customer-discount-reason-'+c.id,c.shipping_discount_reason||'')}<button onclick="saveCustomerDiscount(${c.id})">حفظ الخصم</button><button class="secondary" onclick="manageCustomer(${c.id},'disable')">إيقاف الحساب</button></div>`}</article>`}).join('')||adminEmptyPanel('drivers','لا يوجد عملاء مطابقون','جرب البحث بالاسم أو الهاتف أو البريد.')}
const notificationToneLabels={soft:'نغمة هادئة',clear:'ماريمبا',bell:'جرس معدني',rising:'بيانو صاعد',pulse:'نبض إيقاعي',bright:'رنين زجاجي'};
let notificationPreviewAudio, merchantTonePreview;
function notificationToneSettings(){
  const tones=state.notification_tones;
  if(!tones)return '';
  const defaults={customer:{count:1,interval_seconds:2},driver:{count:0,interval_seconds:8},merchant:{count:4,interval_seconds:2}};
  const options=[...Object.entries(notificationToneLabels),...(state.custom_notification_tones||[]).map(tone=>[tone.id,tone.name])];
  const selectors=[['customer','تطبيق العميل'],['driver','تطبيق الطيار'],['merchant','تطبيق المتاجر']].map(([role,label])=>{
    const repeat=state.notification_repeats?.[role]||defaults[role];
    return `<div class="row"><label>${label}<select name="${role}">${options.map(([key,name])=>
      `<option value="${esc(key)}" ${tones[role]===key?'selected':''}>${esc(name)}</option>`).join('')}</select></label>
      <label>عدد مرات التشغيل<input type="number" name="${role}_count" min="${role==='driver'?0:1}" max="20" required value="${Number(repeat.count)}">
        ${role==='driver'?'<small>٠ يعني التكرار لحد ما عرض الطلب ينتهي.</small>':''}</label>
      <label>الفاصل بالثواني<input type="number" name="${role}_interval" min="1" max="60" required value="${Number(repeat.interval_seconds)}"></label>
      <button type="button" class="secondary" onclick="previewNotificationTone(this.form.elements.${role}.value,'${role}')">اسمع النغمة</button></div>`;
  }).join('');
  return `<section class="card stack"><h3>نغمات إشعارات التطبيقات</h3>
    <form class="stack" onsubmit="uploadNotificationTone(event)">
      <label>إضافة نغمة من الجهاز<input type="file" name="audio_file" accept="audio/*,.mp3,.wav,.m4a" required></label>
      <label>اسم النغمة (اختياري)<input name="tone_name" maxlength="80"></label>
      <small>اختر ملفًا صوتيًا مدته ٣٠ ثانية أو أقل، بحجم أقصاه ١٠ ميجابايت.</small>
      <button type="submit">رفع النغمة</button>
    </form>
    <form id="notification-tone-settings" class="stack" onsubmit="saveNotificationTones(event)">
      ${selectors}<button type="submit">حفظ النغمات</button>
    </form></section>`;
}
async function previewNotificationTone(tone,role){
  try{
    if(role==='merchant'||/^custom-[0-9a-f]{64}$/.test(tone)){
      if(!Object.hasOwn(notificationToneLabels,tone)&&!/^custom-[0-9a-f]{64}$/.test(tone))return;
      merchantTonePreview ||= new window.Audio();
      merchantTonePreview.src='/notification-audio/'+tone+'.wav';
      await merchantTonePreview.play();
      return;
    }
    const Audio=window.AudioContext||window.webkitAudioContext;
    if(!notificationPreviewAudio)notificationPreviewAudio=new Audio();
    await notificationPreviewAudio.resume();
    playNotificationTone(notificationPreviewAudio,tone,'preview');
  }catch{appNotify('تعذر تشغيل معاينة النغمة',{tone:'error'})}
}
async function encodeNotificationTone(file){
  const Audio=window.AudioContext||window.webkitAudioContext;
  const Offline=window.OfflineAudioContext||window.webkitOfflineAudioContext;
  if(!Audio||!Offline)throw Error('الجهاز لا يدعم قراءة ملف النغمة.');
  const context=new Audio();
  let decoded;
  try{
    decoded=await context.decodeAudioData(await file.arrayBuffer());
  }catch{
    throw Error('تعذر قراءة ملف الصوت. جرّب ملف MP3 أو WAV.');
  }finally{
    await context.close();
  }
  if(!(decoded.duration>0&&decoded.duration<=30))throw Error('اختار نغمة مدتها ٣٠ ثانية أو أقل.');
  const rate=24000;
  const frames=Math.max(1,Math.round(decoded.duration*rate));
  const offline=new Offline(1,frames,rate);
  const source=offline.createBufferSource();
  source.buffer=decoded;
  source.connect(offline.destination);
  source.start();
  const samples=(await offline.startRendering()).getChannelData(0);
  const wav=new DataView(new ArrayBuffer(44+frames*2));
  for(const [offset,word] of [[0,'RIFF'],[8,'WAVE'],[12,'fmt '],[36,'data']]){
    for(let i=0;i<4;i++)wav.setUint8(offset+i,word.charCodeAt(i));
  }
  wav.setUint32(4,wav.byteLength-8,true);
  wav.setUint32(16,16,true);
  wav.setUint16(20,1,true);
  wav.setUint16(22,1,true);
  wav.setUint32(24,rate,true);
  wav.setUint32(28,rate*2,true);
  wav.setUint16(32,2,true);
  wav.setUint16(34,16,true);
  wav.setUint32(40,frames*2,true);
  for(let i=0;i<frames;i++){
    const sample=Math.max(-1,Math.min(1,samples[i]));
    wav.setInt16(44+i*2,Math.round(sample*(sample<0?32768:32767)),true);
  }
  return new Promise((resolve,reject)=>{
    const reader=new FileReader();
    reader.onload=()=>resolve(String(reader.result).split(',')[1]);
    reader.onerror=()=>reject(Error('تعذر تجهيز النغمة للرفع.'));
    reader.readAsDataURL(new Blob([wav.buffer],{type:'audio/wav'}));
  });
}
async function uploadNotificationTone(event){
  event.preventDefault();
  const form=event.currentTarget;
  const button=event.submitter||form.querySelector('button');
  const file=form.elements.audio_file.files[0];
  if(!file||file.size>10*1024*1024){
    appNotify('اختار ملف صوت بحجم ١٠ ميجابايت أو أقل.',{tone:'error'});
    return;
  }
  const name=form.elements.tone_name.value.trim()||file.name.replace(/\.[^.]+$/,'').trim().slice(0,80)||'نغمة مخصصة';
  button.disabled=true;
  try{
    const audio=await encodeNotificationTone(file);
    await api('admin/notification-audio',{name,audio});
    form.reset();
    appNotify('تم رفع النغمة. اختارها من قائمة التطبيق واضغط حفظ النغمات.',{tone:'success'});
  }catch(e){appNotify(e.message,{tone:'error'})}
  finally{button.disabled=false}
}
async function saveNotificationTones(event){
  event.preventDefault();
  const fields=event.currentTarget.elements;
  const roles=['customer','driver','merchant'];
  const tones=Object.fromEntries(roles.map(role=>[role,fields[role].value]));
  const repeats=Object.fromEntries(roles.map(role=>[role,{
    count:fields[role+'_count'].valueAsNumber,interval_seconds:fields[role+'_interval'].valueAsNumber
  }]));
  try{
    await api('admin/notification-tones',{...tones,repeats});
    appNotify('تم حفظ نغمات التطبيقات',{tone:'success'});
  }catch(e){appNotify(e.message,{tone:'error'})}
}
function welcomeShippingSettings(settings){
  return `<form class="card stack" onsubmit="saveWelcomeShipping(event)"><h3>خصم التوصيل للعملاء الجدد</h3>
    <div class="row"><label>نسبة الخصم (%)<input name="percent" type="number" min="0" max="100" step="0.1" required value="${Number(settings.welcome_shipping_percent||0)}"></label>
    <label>عدد الطلبات بالخصم<input name="orders" type="number" min="0" max="100000" step="1" required value="${Number(settings.welcome_shipping_orders||0)}"></label>
    <button type="submit">حفظ الخصم الترحيبي</button></div>
    <p class="muted">يُمنح للحسابات الجديدة تلقائيًا. اكتب ٠ في النسبة أو عدد الطلبات لإيقاف منحه للحسابات الجديدة.</p></form>`;
}
async function saveWelcomeShipping(event){
  event.preventDefault();
  const fields=event.currentTarget.elements;
  try{
    await api('admin/welcome-shipping',{percent:fields.percent.value,orders:Number(fields.orders.value)});
    appNotify('تم حفظ الخصم الترحيبي',{tone:'success'});
  }catch(e){appNotify(e.message,{tone:'error'})}
}
function adminCustomers(){const customers=state.customers||[],settings=state.settings||{},threshold=Number(settings.customer_tier_threshold||0),percent=Number(settings.customer_tier_percent||0),scope=settings.customer_tier_scope||'shipping';return `<div class="admin-section-intro"><span>الحسابات</span><h2>العملاء المميزون</h2><p>الأعلى في الطلبات المكتملة يظهرون أولًا. عند كل حد تحدده من الطلبات المكتملة، يحصل العميل على خصم مرة واحدة على الطلب التالي، وبعدها تبدأ دورة عد جديدة.</p></div>${welcomeShippingSettings(settings)}<section class="card"><h3>قاعدة خصم العملاء المميزين</h3><div class="row"><label>عدد الطلبات المكتملة المطلوب<input id="customer-tier-threshold" type="number" min="0" max="100000" step="1" value="${threshold}"></label><label>نسبة الخصم (%)<input id="customer-tier-percent" type="number" min="0" max="100" step=".1" value="${percent}"></label><label>الخصم على<select id="customer-tier-scope"><option value="shipping" ${scope==='shipping'?'selected':''}>رسوم الشحن</option><option value="order" ${scope==='order'?'selected':''}>إجمالي الطلب</option></select></label>${discountReasonField('customer-tier-reason',settings.customer_tier_reason||'')}<button onclick="saveCustomerTier()">حفظ قاعدة الولاء</button></div><p class="muted">تدخل الطلبات المكتملة فقط في العدّ. بعد كل عدد تحدده، يتاح الخصم للطلب التالي مرة واحدة ثم يبدأ العد من جديد. اكتب ٠ في الحد أو النسبة لإيقاف مكافآت الولاء. إذا كان للعميل خصم ثابت على نفس البند، يُطبق الأكبر بينه وبين نسبة الولاء.</p></section><section class="card"><p>عدد الحسابات: <b>${customers.length}</b> · الموقوفة: <b>${customers.filter(c=>c.disabled).length}</b></p><div class="row"><button class="${adminCustomerLimit===10?'':'secondary'}" onclick="adminCustomerLimit=10;render()">أفضل ١٠</button><button class="${adminCustomerLimit===20?'':'secondary'}" onclick="adminCustomerLimit=20;render()">أفضل ٢٠</button><button class="${adminCustomerLimit===0?'':'secondary'}" onclick="adminCustomerLimit=0;render()">كل العملاء</button></div><label>ابحث بالاسم أو الهاتف أو البريد<input type="search" value="${esc(adminCustomerQuery)}" data-admin-filter oninput="adminCustomerQuery=this.value;$('customer-list').innerHTML=adminCustomerRows()"></label><div id="customer-list" class="admin-people-grid">${adminCustomerRows()}</div></section>`}
async function saveCustomerTier(){const thresholdRaw=$('customer-tier-threshold')?.value.trim(),percentRaw=$('customer-tier-percent')?.value.trim(),threshold=Number(thresholdRaw),percent=Number(percentRaw),scope=$('customer-tier-scope')?.value;if(thresholdRaw===''||percentRaw===''||!Number.isInteger(threshold)||threshold<0||threshold>100000||!Number.isFinite(percent)||percent<0||percent>100)return alert('اكتب عدد طلبات صحيحًا ونسبة من ٠ إلى ١٠٠٪');if(!await window.appConfirm(threshold===0||percent===0?'حفظ الإعداد وإيقاف خصم الولاء التلقائي؟':'تطبيق خصم '+percent+'٪ على '+(scope==='shipping'?'الشحن':'إجمالي الطلب')+' مرة واحدة بعد كل '+threshold+' طلب مكتمل؟'))return;try{await featureAPI('admin/customer-tier',{threshold,percent,scope,reason:$('customer-tier-reason').value.trim()});await refresh()}catch(e){alert(e.message)}}
async function manageCustomer(id,action){const prompt=action==='disable'?'إيقاف دخول هذا العميل؟ سيبقى سجل طلباته والخصومات محفوظًا.':'إعادة تفعيل حساب العميل؟';if(!await window.appConfirm(prompt))return;try{await featureAPI('admin/customer',{user_id:id,action});await refresh()}catch(e){alert(e.message)}}
const customerDiscountBusy=new Set();
async function saveCustomerDiscount(id){if(customerDiscountBusy.has(id))return;const scope=$('customer-discount-scope-'+id)?.value,frequency=$('customer-discount-frequency-'+id)?.value,raw=$('customer-discount-amount-'+id)?.value.trim(),amount=Number(raw);if(raw===''||!Number.isFinite(amount)||amount<0||amount>10000)return alert('اكتب خصمًا من ٠ إلى ١٠٠٠٠ جنيه');const scopeName=scope==='shipping'?'الشحن':'إجمالي الطلب',frequencyName=frequency==='once'?'الطلب القادم فقط':'كل الطلبات',prompt=amount===0?(frequency==='once'?'إلغاء الخصم المعلّق للطلب القادم على '+scopeName+'؟':'إلغاء الخصم المستمر على '+scopeName+'؟'):'تطبيق خصم '+amount+' جنيه على '+scopeName+' في '+frequencyName+'؟';if(!await window.appConfirm(prompt,{title:'تأكيد خصم العميل',confirmText:'تأكيد الخصم',cancelText:'إلغاء'}))return;customerDiscountBusy.add(id);const button=document.querySelector('[onclick="saveCustomerDiscount('+id+')"]');if(button){button.disabled=true;button.textContent='جارٍ حفظ الخصم…'}try{await featureAPI('admin/customer',{user_id:id,action:'discount',scope,frequency,amount,reason:$('customer-discount-reason-'+id)?.value.trim()||''});window.appNotify(amount===0?'تم إلغاء الخصم':'تم حفظ خصم العميل',{tone:'success'});void refresh(true).catch(()=>{})}catch(e){alert(e.message)}finally{customerDiscountBusy.delete(id);if(button?.isConnected){button.disabled=false;button.textContent='حفظ الخصم'}}}
async function setFeatured(id,featured){try{await featureAPI('admin/featured',{user_id:id,action:'mark',featured});await refresh()}catch(e){alert(e.message)}}
async function giveFeaturedReward(id,action){const amount=Number($('reward-'+id)?.value);if(!Number.isFinite(amount)||amount<.01||amount>10000)return alert('اكتب مبلغًا صحيحًا');if(!await window.appConfirm('تأكيد إضافة '+amount+' جنيه؟'))return;try{await featureAPI('admin/featured',{user_id:id,action,amount,reason:$('reward-reason-'+id)?.value.trim()||''});await refresh()}catch(e){alert(e.message)}}
function adminDriverShifts(){const all=state.driver_shifts||[],shifts=all.filter(s=>shiftReviewArchive?(s.review_status!=='pending'&&(!s.second_photo_at||s.second_review_status!=='pending')):(s.review_status==='pending'||(s.second_photo_at&&s.second_review_status==='pending'))),pendingCount=all.filter(s=>s.review_status==='pending'||(s.second_photo_at&&s.second_review_status==='pending')).length,archiveCount=all.length-pendingCount,startCount=all.filter(s=>s.has_selfie).length,secondCount=all.filter(s=>s.has_second_selfie).length,deletedCount=all.filter(s=>s.review_status==='deleted').length+all.filter(s=>s.second_review_status==='deleted').length;return `<section class="shift-review-page"><div class="admin-section-intro"><span>مراجعة الهوية</span><h2>شيفتات الطيارين</h2><p>راجع صور بداية الشيفت والصورة الثانية. يمكنك حذف أي صورة من المراجعة أو الأرشيف مع بقاء سجل الشيفت.</p></div><div class="shift-photo-summary"><span>صور البداية الموجودة: <b>${startCount}</b></span><span>صور منتصف الشيفت الموجودة: <b>${secondCount}</b></span><span>صور محذوفة: <b>${deletedCount}</b></span></div><div class="shift-review-tabs"><button class="${!shiftReviewArchive?'on':''}" data-staff-read onclick="shiftReviewArchive=false;render()">تنتظر المراجعة (${pendingCount})</button><button class="${shiftReviewArchive?'on':''}" data-staff-read onclick="shiftReviewArchive=true;render()">الأرشيف (${archiveCount})</button></div><div class="shift-review-grid">${shifts.map(s=>`<article class="card shift-review-card"><div class="shift-review-head"><div class="wallet-avatar">${s.photo?`<img src="${esc(s.photo)}" alt="صورة ${esc(s.name)}" onerror="this.remove()">`:esc((s.name||'ط').charAt(0))}</div><div><h3>${esc(s.name)}</h3><small>شيفت #${s.id} · ${esc(new Date(s.started_at).toLocaleString('ar-EG',{timeZone:'Africa/Cairo'}))}</small><p>${esc(s.email||'بدون بريد')}</p></div></div><span class="tag">${s.review_status==='confirmed'?'تم تأكيد الهوية':s.review_status==='warned'?'إنذار الهوية':s.review_status==='deleted'?'تم حذف صورة البداية':'بانتظار المراجعة'}${s.restored_at?' · أعيد تفعيل الحساب':''}</span><div class="shift-photo-actions">${s.has_selfie?`<div class="shift-photo-item"><button onclick="viewShiftPhoto(${s.id})">📷 صورة بداية الشيفت</button><button type="button" class="secondary" onclick="deleteShiftPhoto(${s.id})">حذف الصورة</button></div>`:''}${s.has_second_selfie?`<div class="shift-photo-item"><button onclick="viewShiftPhoto(${s.id},true)">📷 الصورة الثانية</button><button type="button" class="secondary" onclick="deleteShiftPhoto(${s.id},true)">حذف الصورة</button></div>`:''}</div><div id="shift-photo-${s.id}"></div>${s.second_photo_at||s.second_review_status==='deleted'?`<div id="shift-photo-${s.id}-second"></div><p class="muted">الصورة الثانية ${s.second_photo_at?esc(new Date(s.second_photo_at).toLocaleString('ar-EG',{timeZone:'Africa/Cairo'})):' · '+(s.second_reviewed_at?esc(new Date(s.second_reviewed_at).toLocaleString('ar-EG',{timeZone:'Africa/Cairo'})):'')} · ${s.second_review_status==='confirmed'?'تم تأكيدها':s.second_review_status==='warned'?'إنذار':s.second_review_status==='deleted'?'تم حذفها':'تنتظر المراجعة'}</p>${s.second_review_status==='pending'&&s.has_second_selfie?`<div class="shift-decision"><button onclick="reviewDriverShift(${s.id},'confirm_second')">تأكيد الصورة الثانية</button><button class="secondary" onclick="reviewDriverShift(${s.id},'warn_second')">إنذار وإيقاف</button></div>`:''}`:''}${s.review_status==='pending'&&s.has_selfie?`<div class="shift-decision"><button onclick="reviewDriverShift(${s.id},'confirm')">تأكيد الهوية</button><button class="secondary" onclick="reviewDriverShift(${s.id},'warn')">إنذار وإيقاف الحساب</button></div>`:''}${s.identity_blocked_shift===s.id?`<p class="muted">الحساب موقوف. راجع الطلبات الجارية قبل إعادة التفعيل.</p><button onclick="reviewDriverShift(${s.id},'restore')">إعادة تفعيل الحساب</button>`:''}</article>`).join('')||'<div class="card empty">لا توجد صور في هذا العرض.</div>'}</div></section>`}
async function reviewDriverShift(id,action){if(!await window.appConfirm(action.startsWith('warn')?'إيقاف حساب الطيار بسبب عدم تطابق الهوية؟ لن يتمكن من استخدام التطبيق حتى تعيد تفعيله.':action==='restore'?'تأكدت من الطيار الصحيح؟ سيحتاج صورة شيفت جديدة بعد إعادة التفعيل.':'تأكيد هوية الطيار ونقل الصورة للأرشيف؟'))return;try{await featureAPI('admin/shift/review',{id,action});await refresh()}catch(e){alert(e.message)}}

async function deleteShiftPhoto(id,second=false){const label=second?'الصورة الثانية':'صورة بداية الشيفت';if(!await window.appConfirm('حذف '+label+' نهائيًا؟ سيبقى سجل الشيفت محفوظًا.'))return;try{await featureAPI('admin/shift/review',{id,action:'delete_photo',second});const shift=(state.driver_shifts||[]).find(s=>s.id===id);if(shift){if(second){shift.has_second_selfie=false;shift.second_photo_at=null;shift.second_review_status='deleted'}else{shift.has_selfie=false;shift.review_status='deleted'}}render()}catch(e){alert(e.message)}}
async function viewShiftPhoto(id,second=false){try{const r=await featureAPI('admin/shift/photo',{id,second});const img=document.createElement('img');img.className='shift-selfie';img.alt='صورة وجه الطيار في بداية الشيفت';img.src=r.photo;const root=$('shift-photo-'+id+(second?'-second':''));if(root)root.replaceChildren(img)}catch(e){alert(e.message)}}
window.addEventListener('pagehide',closeShiftCamera);

const teamSections=[['admin-overview','الرئيسية'],['admin-orders','الطلبات'],['admin-driver-list','الطيارون'],['admin-driver-shifts','الشيفتات'],['admin-map-section','الخريطة'],['admin-daily','حركة الأيام'],['admin-activity','حركة الصرف والسجل'],['admin-products','المنتجات'],['admin-merchants','المحلات'],['admin-categories','الأقسام'],['admin-delivery-rate','أسعار التوصيل'],['admin-commission','نسب ولعه'],['admin-services','الخدمات'],['admin-ratings','التقييمات'],['admin-featured','المميزون'],['admin-support','الدعم']];
function adminTeamPage(){return `<section class="team-page"><div class="admin-section-intro"><span>إدارة الوصول</span><h2>أعضاء الفريق</h2><p>كل عضو يدخل باسم مستخدم وكلمة مرور. تحدد له الأقسام التي يطّلع عليها، بصلاحية عرض فقط. المحفظة والإعدادات والتعديل للمسؤول الرئيسي.</p></div><div class="team-layout"><form class="card team-form" onsubmit="event.preventDefault();createTeamMember()"><h3>إضافة عضو فريق</h3><label>اسم الموظف<input id="team-name" required maxlength="80"></label><label>اسم المستخدم<input id="team-username" required autocomplete="off" maxlength="32"></label><label>كلمة المرور · 10 أحرف على الأقل<input id="team-password" type="password" required minlength="10" autocomplete="new-password"></label><h4>الأقسام المسموح بعرضها</h4><div class="team-permissions">${teamSections.map(([id,label])=>`<label><input type="checkbox" name="team-section" value="${id}"> ${label}</label>`).join('')}</div><button type="submit">حفظ العضو</button><p id="team-status" role="status"></p></form><div class="team-members">${(state.staff_members||[]).map(m=>{let allowed=[];try{allowed=JSON.parse(m.permissions)}catch{}return `<article class="card team-member"><div class="team-member-head"><span class="team-avatar">${esc(m.name.charAt(0))}</span><div><strong>${esc(m.name)}</strong><small>@${esc(m.username)} · ${m.disabled?'موقوف':'نشط'}</small></div></div><div class="team-permissions">${teamSections.map(([id,label])=>`<label><input type="checkbox" data-member="${m.id}" value="${id}" ${allowed.includes(id)?'checked':''}> ${label}</label>`).join('')}</div><div class="row"><button onclick="saveTeamMember(${m.id})">حفظ الصلاحيات</button><button class="secondary" onclick="toggleTeamMember(${m.id},'${m.disabled?'enable':'disable'}')">${m.disabled?'تفعيل':'إيقاف الدخول'}</button></div></article>`}).join('')||'<div class="card empty">مافيش موظفين مضافين حتى الآن.</div>'}</div></div></section>`}
async function createTeamMember(){let button=document.querySelector('.team-form button[type=submit]');button.disabled=true;try{await featureAPI('admin/team',{action:'create',name:$('team-name').value.trim(),username:$('team-username').value.trim(),password:$('team-password').value,permissions:[...document.querySelectorAll('[name=team-section]:checked')].map(x=>x.value)});await refresh()}catch(e){$('team-status').textContent=e.message}finally{if(button.isConnected)button.disabled=false}}
async function saveTeamMember(id){try{await featureAPI('admin/team',{action:'update',id,permissions:[...document.querySelectorAll('[data-member="'+id+'"]:checked')].map(x=>x.value)});await refresh()}catch(e){alert(e.message)}}
async function toggleTeamMember(id,action){if(!await window.appConfirm(action==='disable'?'إيقاف دخول هذا الموظف الآن؟':'تفعيل حساب الموظف؟'))return;try{await featureAPI('admin/team',{action,id});await refresh()}catch(e){alert(e.message)}}
function enforceStaffReadOnly(){if(!Array.isArray(state?.staff_permissions))return;document.querySelectorAll('#admin-workspace button').forEach(b=>{const h=b.getAttribute('onclick')||'';if(!b.hasAttribute('data-staff-read')&&!/^(?:adminViewOrders|toggleAdminMenu|refresh|openDailyOrder|openDriverTrip|openDriverTrips|openDriverChat|openArchivedChat|loadAdminActivity|viewShiftPhoto|render|refreshAdminProductList|openOrderArchive|openAdminPage|showAllDriverTrips|clearDriverTripDate|closeDriverDialog|loadDriverChat|loadOrderChat|viewOrderProof)\(/.test(h)){b.disabled=true;b.title='للعرض فقط'}})}
let allProductViewQuery='',allProductViewLimit=100,allProductViewCategory='',allProductSelected=new Set();
function currentAllProducts(){return state.products.filter(p=>(!allProductViewCategory||p.category===allProductViewCategory)&&matchesSearch([p.name,p.category,state.merchants.find(m=>m.id===p.merchant_id)?.name||''].join(' '),allProductViewQuery))}
function renderAllProductsTable(){const items=currentAllProducts(),visible=items.slice(0,allProductViewLimit),allChecked=items.length>0&&items.every(p=>allProductSelected.has(String(p.id)));const rows=visible.map(p=>'<tr><td><input type="checkbox" aria-label="تحديد '+esc(p.name)+'" '+(allProductSelected.has(String(p.id))?'checked':'')+' onchange="toggleAllProductSelection(\''+p.id+'\',this.checked)"></td><td>'+esc(p.id)+'</td><td>'+esc(p.name)+'</td><td>'+esc(p.category)+'</td><td>'+esc(state.merchants.find(m=>m.id===p.merchant_id)?.name||'—')+'</td><td>'+esc(p.price_pending?'بدون سعر':Number(p.price||0).toFixed(2))+'</td><td>'+esc(p.stock??0)+'</td><td>'+esc(p.active?'منشور':'غير منشور')+'</td></tr>').join('');return '<p class="all-products-summary">محدد '+allProductSelected.size+' · عرض '+visible.length+' من '+items.length+' منتج'+(allProductViewCategory?' في قسم '+esc(allProductViewCategory):'')+'</p><div class="all-products-table-wrap"><table class="all-products-table"><thead><tr><th><input type="checkbox" aria-label="تحديد كل المنتجات" '+(allChecked?'checked':'')+' onchange="selectAllMatchingProducts(this.checked)"></th><th>الرقم</th><th>اسم المنتج</th><th>القسم</th><th>المحل</th><th>السعر جنيه</th><th>الكمية</th><th>الحالة</th></tr></thead><tbody>'+rows+'</tbody></table></div>'+(items.length>allProductViewLimit?'<button type="button" class="secondary" onclick="showMoreAllProducts()">عرض ١٠٠ منتج إضافي</button>':'')}
function toggleAllProductSelection(id,checked){checked?allProductSelected.add(String(id)):allProductSelected.delete(String(id));const box=$('all-products-table');if(box)box.innerHTML=renderAllProductsTable()}
function selectAllMatchingProducts(checked){currentAllProducts().forEach(p=>checked?allProductSelected.add(String(p.id)):allProductSelected.delete(String(p.id)));const box=$('all-products-table');if(box)box.innerHTML=renderAllProductsTable()}
function searchAllProducts(value){allProductViewQuery=value;allProductViewLimit=100;const box=$('all-products-table');if(box)box.innerHTML=renderAllProductsTable()}
function filterAllProductsByCategory(value){allProductViewCategory=value;allProductViewLimit=100;const box=$('all-products-table');if(box)box.innerHTML=renderAllProductsTable()}
function showMoreAllProducts(){allProductViewLimit+=100;const box=$('all-products-table');if(box)box.innerHTML=renderAllProductsTable()}
function openAllProductsDialog(){if(tab!=='admin'||!state?.products)return;allProductViewQuery='';allProductViewCategory='';allProductViewLimit=100;allProductSelected.clear();let dialog=$('all-products-dialog');if(dialog)dialog.remove();dialog=document.createElement('dialog');dialog.id='all-products-dialog';dialog.className='all-products-dialog';const categoryOptions=['<option value="">كل الأقسام</option>',...state.categories.map(c=>'<option value="'+esc(c.name)+'">'+esc(c.name)+'</option>')].join('');dialog.innerHTML='<div class="all-products-dialog-head"><div><h2>استيراد المنتجات</h2><p>اختَر قسمًا أو حدّد كل المنتجات، نزّلها في CSV وعدّل الملف، ثم اسحبه هنا لاستيراد التعديلات.</p></div><button type="button" class="secondary" onclick="$(\'all-products-dialog\').close()">إغلاق</button></div><div class="product-catalog-controls"><label>القسم<select id="all-products-category" onchange="filterAllProductsByCategory(this.value)">'+categoryOptions+'</select></label><label>بحث في المنتجات<input id="all-products-search" oninput="searchAllProducts(this.value)" placeholder="اكتب اسم المنتج"></label></div><div id="all-products-table">'+renderAllProductsTable()+'</div><div class="product-import-actions"><button type="button" onclick="downloadSelectedProducts()">تنزيل المنتجات المحددة CSV</button><button type="button" class="secondary" onclick="downloadPriceSheet()">تنزيل كل المنتجات CSV</button></div><div class="product-file-import"><h3>رفع ملف المنتجات</h3><p>عدّل الأسعار أو الكميات في الملف، ثم اختره أو اسحبه إلى المربع. الخانات الفارغة تظل كما هي.</p><label class="product-file-drop" ondragover="event.preventDefault()" ondrop="event.preventDefault();previewProductCsv(event.dataTransfer.files[0])">اختر أو اسحب ملف CSV أو Excel هنا<input id="product-csv-file" type="file" accept=".csv,.xlsx,.xls,text/csv,application/vnd.openxmlformats-officedocument.spreadsheetml.sheet,application/vnd.ms-excel" onchange="previewProductCsv(this.files[0])"></label><button type="button" class="secondary" onclick="openProductCsvImport()">اختيار ملف للاستيراد</button><div id="product-csv-preview" aria-live="polite"></div></div>';document.body.append(dialog);dialog.showModal()}
function downloadSelectedProducts(){const picked=state.products.filter(p=>allProductSelected.has(String(p.id)));if(!picked.length)return alert('حدد المنتجات أولًا');downloadPriceSheet(picked,'المنتجات-المحددة-ولعه.csv')}
function openProductCsvImport(){const input=$('product-csv-file');if(input)input.click()}
function openAdminCatalogFileImport(merchantId,sectionsOnly=false){
  const merchants=(state.merchants||[]).filter(merchant=>merchant.active&&!merchant.deleted&&(!merchantId||merchant.id===merchantId));
  if(!merchants.length){
    alert('اختار محل نشط عشان تضيف له المنتجات.');
    return;
  }
  openCatalogFileImport({request:apiRequest,merchants,merchantId,sectionsOnly});
}
function adminProductImportPage(){const opts=['<option value="">كل الأقسام</option>',...state.categories.map(c=>'<option value="'+esc(c.name)+'">'+esc(c.name)+'</option>')].join('');return '<section class="product-import-page"><div class="admin-section-intro"><span>إدارة الكتالوج</span><h2>استيراد المنتجات</h2><p>أضف دفعة منتجات إلى محل، أو حدّث بيانات المنتجات الموجودة.</p></div><div class="card product-import-card"><label class="product-import-category-label">القسم المطلوب<select id="product-import-category" onchange="updateProductImportCount()">'+opts+'</select></label><p id="product-import-count" class="muted">'+state.products.length+' منتج في كل الأقسام</p><div class="product-import-actions"><button type="button" onclick="openAdminCatalogFileImport()">إضافة منتجات من Excel أو PDF</button><button type="button" onclick="openImportProductsFile()">تحديث المنتجات من ملف</button><button type="button" class="secondary" onclick="downloadImportCategorySheet()">تنزيل ملف المنتجات للتعديل</button></div><label class="product-file-drop" ondragover="event.preventDefault()" ondrop="event.preventDefault();previewProductCsv(event.dataTransfer.files[0])">اختر أو اسحب ملف CSV أو Excel هنا<input id="product-import-file" type="file" accept=".csv,.xlsx,.xls,text/csv,application/vnd.openxmlformats-officedocument.spreadsheetml.sheet,application/vnd.ms-excel" onchange="previewProductCsv(this.files[0])"></label><p class="muted">الملف يُحدّث المنتجات الموجودة فقط. لتنزيل ملف القسم، اختر القسم ثم اضغط «تنزيل ملف المنتجات للتعديل».</p><div id="product-csv-preview" aria-live="polite"></div></div></section>'}
function updateProductImportCount(){const select=$('product-import-category'),label=$('product-import-count');if(!select||!label)return;const category=select.value;const count=category?state.products.filter(p=>p.category===category).length:state.products.length;label.textContent=count+' منتج '+(category?'في قسم '+category:'في كل الأقسام')}
function openImportProductsFile(){const input=$('product-import-file');if(input)input.click()}
function downloadImportCategorySheet(){const category=$('product-import-category')?.value||'';const products=category?state.products.filter(p=>p.category===category):state.products;downloadPriceSheet(products,category?'منتجات-'+category+'-ولعه.csv':'كل-المنتجات-ولعه.csv')}
function openAdminCategoryProducts(name){return openAdminPage('admin-products',name)}
function changeAdminProductCategory(name){adminProductCategory=name;adminProductQuery='';adminProductLimit=40;render()}
function toggleAdminProductTrash(){adminProductTrash=!adminProductTrash;adminProductQuery='';adminProductLimit=40;render()}
let selectedAdminMerchantId=null;
function openAdminMerchant(id){
  const merchant=state.merchants.find(m=>m.id===id&&!m.deleted);
  if(!merchant)return;
  selectedAdminMerchantId=id;
  adminProductCategory='';
  adminProductQuery='';
  adminProductLimit=40;
  adminProductTrash=false;
  adminStoreSection=null;
  window.pendingProductCsvRows=null;
  render();
  window.scrollTo(0,0);
}
function adminMerchantPage(){
  const merchant=state.merchants.find(m=>m.id===selectedAdminMerchantId&&!m.deleted);
  if(!merchant)return `<section class="card"><p>المحل غير موجود.</p><button onclick="openAdminPage('admin-merchants')">الرجوع للمحلات</button></section>`;
  const staff=Array.isArray(state.staff_permissions);
  return `<section class="card"><button type="button" class="secondary" onclick="openAdminPage('admin-merchants')">الرجوع للمحلات</button>
    <h2>${esc(merchant.name)}</h2>
    <p>${esc(merchant.category)} · ${esc(merchant.area)} · ${merchant.active?'نشط':'متوقف'}</p>
    <p>${esc(merchant.address||'العنوان غير مسجل')}</p>
    ${staff?'':`<button type="button" onclick="editMerchant(${merchant.id})">تعديل الاسم والعنوان والموقع</button>`}</section>
    ${staff?'':`<details class="card"><summary>إدارة حساب دخول المحل</summary>
      <form onsubmit="event.preventDefault();saveStoreAccount(this,${merchant.id})">
        <label>اسم المستخدم<input name="username" required autocomplete="off" dir="ltr"></label>
        <label>كلمة المرور الجديدة<input name="password" type="password" required minlength="10" maxlength="128" autocomplete="new-password"></label>
        <button>حفظ حساب المتجر</button>
      </form></details>`}
    ${staff?'':`<details class="card"><summary>استيراد وتنزيل منتجات المحل</summary>
      <button type="button" class="secondary" onclick="downloadAdminMerchantSheet(${merchant.id})">تنزيل ملف منتجات المحل CSV</button>
      <p>استخدم الملف لتحديث السعر والكمية. لإضافة منتج جديد اكتب اسمه واترك رقم المنتج فارغًا. المنتجات الجديدة تُحفظ مخفية حتى تراجعها وتنشرها. لو الاسم موجود بالفعل، عدّل صف المنتج برقم المنتج.</p>
      <label>رفع ملف CSV أو Excel<input type="file" accept=".csv,.xlsx,.xls" onchange="previewProductCsv(this.files[0],${merchant.id})"></label>
      <div id="product-csv-preview" aria-live="polite"></div></details>`}
    ${!staff||state.staff_permissions.includes('admin-products')?adminProductStudio(merchant):''}`;
}
async function saveStoreAccount(form,merchantId){
  const fields=new FormData(form);
  try{
    await api('admin/store-account',{merchant_id:merchantId,username:fields.get('username'),password:fields.get('password')});
    form.reset();
    appNotify('تم حفظ حساب دخول المحل',{tone:'success'});
  }catch(error){alert(error.message)}
}
function downloadAdminMerchantSheet(id){
  const merchant=state.merchants.find(m=>m.id===id&&!m.deleted);
  if(merchant)downloadPriceSheet(state.products.filter(p=>p.merchant_id===id),'منتجات-'+merchant.name+'.csv');
}
function adminProductStudio(merchant=null){
 const category=merchant?.category||adminProductCategory,scopeName=merchant?.name||category||'كل الأقسام',staff=Array.isArray(state.staff_permissions);
 const products=state.products.filter(p=>merchant?p.merchant_id===merchant.id:!category||p.category===category),total=products.length,priced=products.filter(p=>Number(p.price)>0&&!p.price_pending).length;
 const createCategories=state.categories.filter(c=>c.active||c.name===category),createCategory=category||createCategories[0]?.name||'';
 const merchants=merchant?[merchant]:state.merchants.filter(m=>m.active&&!m.deleted&&(!category||m.category===createCategory));
 const archived=(state.archived_products||[]).filter(p=>merchant?p.merchant_id===merchant.id:!category||p.category===category).length;
 return `<section class="catalog-studio">
 ${merchant?'':`<div class="catalog-heading-layout"><aside class="card catalog-export-tools"><span>ملف القسم</span><h3>تنزيل المنتجات</h3><p>نزّل بيانات ${esc(scopeName)} وأسعارها.</p><button type="button" class="secondary" onclick="downloadPriceSheet(state.products.filter(p=>!adminProductCategory||p.category===adminProductCategory))">تنزيل منتجات ${esc(scopeName)} CSV</button></aside><div class="admin-section-intro"><span>كتالوج ولعه</span><h2>${esc(category?'منتجات '+category:'إدارة المنتجات')}</h2><p>عدّل السعر والكمية، أضف منتجًا أو احذفه من القسم.</p><button type="button" class="secondary" onclick="openAdminPage('admin-categories')">الرجوع إلى الأقسام</button></div></div>`}
 <div class="studio-stats"><article><span>منتجات ${esc(scopeName)}</span><strong>${total}</strong><small>المنتجات الموجودة في القائمة</small></article><article><span>منتجات لها أسعار</span><strong>${priced}</strong><small>سعر محدد للمنتج</small></article><article><span>بدون سعر</span><strong>${total-priced}</strong><small>تحتاج مراجعة السعر</small></article></div>
 ${merchant&&!adminProductTrash?adminStoreSectionFilter(products)+adminSectionNames(products):''}
 ${merchant?'':`<label>عرض قسم محدد<select aria-label="تصفية المنتجات بالقسم" onchange="changeAdminProductCategory(this.value)"><option value="">كل الأقسام</option>${state.categories.map(c=>`<option value="${esc(c.name)}" ${c.name===category?'selected':''}>${esc(c.name)}</option>`).join('')}</select></label>`}
 ${staff?'':`<div class="row"><button type="button" class="secondary" onclick="openAdminCatalogFileImport(${merchant?.id||''})">إضافة منتجات من ملف</button>${merchant&&!adminProductTrash?`<button type="button" class="secondary" onclick="openAdminCatalogFileImport(${merchant.id},true)">تصنيف المنتجات من Excel</button>`:''}<button type="button" class="secondary" onclick="toggleAdminProductTrash()">${adminProductTrash?'عرض المنتجات الحالية':'المحذوفات ('+archived+')'}</button>${merchant&&total&&!adminProductTrash?`<button type="button" class="secondary" onclick="archiveStoreProducts(${merchant.id},this)">حذف كل منتجات المحل</button>`:''}</div>`}
 ${staff||adminProductTrash?'':`<details class="card catalog-create"><summary>✚ إضافة منتج جديد ${merchant?'إلى '+esc(merchant.name):category?'إلى '+esc(category):''}<small>الاسم والسعر والكمية والصورة</small></summary><div class="catalog-create-body"><label>اسم المنتج<input id="p-name" placeholder="مثال: أرز ١ كجم"></label><label>القسم<select id="p-category" ${category?'disabled':''} onchange="renderProductMerchantChoices()">${options(createCategories.map(c=>c.name),createCategory)}</select></label><label>مكان الاستلام<select id="p-merchant" ${merchant?'disabled':''}>${merchants.map(m=>`<option value="${m.id}" data-category="${esc(m.category)}">${esc(m.name)} · ${esc(m.area)}</option>`).join('')}</select></label><label>القسم داخل المتجر (اختياري)<input id="p-section" maxlength="80" list="admin-section-names" placeholder="مثال: الألبان"></label><label>السعر بالجنيه<input id="p-price" type="number" min="0" step="0.01" placeholder="0.00"></label><label>الكمية المتاحة<input id="p-stock" type="number" min="0" step="1" value="100"></label><label>صورة المنتج<input id="p-image" type="file" accept="image/png,image/jpeg,image/webp"></label><label class="catalog-check"><input id="p-rx" type="checkbox"> يحتاج وصفة طبية</label><button onclick="addProduct()">حفظ المنتج</button></div>${!merchant&&(!category||category==='سوبر ماركت')?`<details class="import-panel"><summary>استيراد أسماء منتجات كمسودات</summary><p>كل منتج في سطر؛ أضف السعر والكمية بعد الاستيراد.</p><label>السوبر ماركت<select id="import-merchant">${state.merchants.filter(m=>m.active&&m.category==='سوبر ماركت').map(m=>`<option value="${m.id}">${esc(m.name)}</option>`).join('')}</select></label><label>أسماء المنتجات<textarea id="import-names" placeholder="اسم المنتج — الحجم\nاسم المنتج التالي"></textarea></label><button onclick="importProductNames()">استيراد المسودات</button></details>`:''}</details>`}
 <section class="catalog-list-head"><div><h3>${adminProductTrash?'المنتجات المحذوفة':'قائمة المنتجات'}${merchant?' · '+esc(merchant.name):category?' · '+esc(category):''}</h3><p>${adminProductTrash?'استرجع المنتج أولًا؛ سيظل مخفيًا حتى تراجعه وتنشره.':'ابحث عن المنتج، ثم احفظ تعديلاتك من بطاقته.'}</p></div><label>بحث داخل ${esc(scopeName)}<input aria-label="بحث المنتجات" value="${esc(adminProductQuery)}" data-admin-filter oninput="adminProductQuery=this.value;adminProductLimit=40;refreshAdminProductList()" placeholder="ابحث عن منتج…"></label></section><div class="card" id="admin-product-list">${adminProductRows()}</div></section>`
}
async function archiveStoreProducts(id,button){
  const merchant=state.merchants.find(shop=>shop.id===id&&!shop.deleted);
  const count=state.products.filter(product=>product.merchant_id===id).length;
  if(!merchant||!count||button.disabled)return;
  button.disabled=true;
  try{
    const confirmed=await appConfirm('نقل كل منتجات «'+merchant.name+'» ('+count+' منتج) للمحذوفات؟ يمكنك استرجاع المنتجات من المحذوفات.',{
      title:'حذف كل منتجات المحل',confirmText:'نقل للمحذوفات',cancelText:'رجوع',tone:'danger'
    });
    if(!confirmed)return;
    const result=await apiRequest('products/archive-store',{merchant_id:id,confirm_name:merchant.name,expected_count:count});
    appNotify('تم نقل '+result.archived+' منتج للمحذوفات.',{tone:'success'});
  }catch(error){alert(error.message)}
  finally{button.disabled=false}
}
async function archiveAdminProduct(id,button){const p=state.products.find(p=>p.id===id);if(!p||!await window.appConfirm('حذف «'+p.name+'» من قسم '+p.category+'؟ يمكنك استرجاعه من المحذوفات، والطلبات السابقة محفوظة.',{title:'حذف المنتج',confirmText:'حذف المنتج',cancelText:'رجوع'}))return;if(button)button.disabled=true;try{await api('product/archive',{id,confirm_name:p.name})}catch(e){if(button?.isConnected)button.disabled=false;alert(e.message)}}
async function restoreAdminProduct(id,button){if(button)button.disabled=true;try{await api('product/restore',{id})}catch(e){if(button?.isConnected)button.disabled=false;alert(e.message)}}
function archivedAdminProductRows(){const items=adminProductItems(),visible=items.slice(0,adminProductLimit);return `<p class="admin-product-count">${items.length} منتج محذوف · عرض ${visible.length}</p><div class="admin-product-grid">${visible.map(p=>`<article class="admin-product-card"><div class="admin-product-head"><div><strong>${esc(p.name)}</strong><small>${esc(p.category)} · رقم ${p.id}</small></div></div><div class="admin-product-actions"><button type="button" onclick="restoreAdminProduct(${p.id},this)">استرجاع المنتج</button></div></article>`).join('')||'<p class="empty">لا توجد منتجات محذوفة في هذا القسم.</p>'}</div>${items.length>adminProductLimit?'<button onclick="adminProductLimit+=40;refreshAdminProductList()">عرض المزيد</button>':''}`}

function adminCommissionStudio(){const kinds=[{key:'products',label:'توصيل المنتجات',icon:'▣',hint:'منتجات السوبر ماركت والصيدلية'},{key:'delivery',label:'توصيل أوردر',icon:'↗',hint:'طلبات التوصيل المباشر'},{key:'custom',label:'خدمة أخرى',icon:'✦',hint:'الخدمات الخاصة'},...rideVehicles.map(v=>({key:v.key,label:v.label,icon:v.icon,hint:'المشاوير بهذه المركبة'}))];return `<section class="commission-studio"><div class="admin-section-intro"><span>إدارة العمولات</span><h2>نسب ولعه</h2><p>كل خدمة لها نسبتها الخاصة، وتثبت على الطلب وقت تسعيره.</p></div><div class="commission-note"><span>٪</span><p><strong>مثال سريع</strong><br>لو سعر التوصيل ٥٠ جنيه ونسبة ولعه ١٠٪: حصة ولعه ٥ جنيه، وصافي الطيار ٤٥ جنيه.</p></div><div class="commission-grid">${kinds.map(v=>`<article class="commission-tile"><div class="commission-tile-head"><span class="commission-icon">${v.icon}</span><div><strong>${esc(v.label)}</strong><small>${esc(v.hint)}</small></div></div><div class="commission-current"><span>النسبة الحالية</span><b>${esc(state.settings['commission_'+v.key]||'0')}٪</b></div><label>تعديل النسبة المئوية<input id="commission-rate-${v.key}" type="number" min="0" max="100" step="0.01" value="${esc(state.settings['commission_'+v.key]||'0')}" inputmode="decimal"></label><button onclick="saveCommissionRate('${v.key}')">حفظ نسبة ${esc(v.label)}</button></article>`).join('')}</div></section>`}

function adminCatalogCards(kind){const categories=kind==='categories',items=categories?state.categories:state.services,staff=Array.isArray(state.staff_permissions);return `<section class="catalog-studio"><div class="admin-section-intro"><span>تنظيم التطبيق</span><h2>${categories?'أقسام المنتجات':'الخدمات'}</h2><p>${categories?'صور واضحة وأقسام مرتبة لتسهيل اختيار العميل.':'خدمات ولعه وحالة ظهورها في تطبيق العميل.'}</p></div>${staff?'':`<div class="card"><label>${categories?'اسم القسم الجديد':'اسم الخدمة الجديدة'}<input id="${categories?'category-name':'service-name'}" placeholder="${categories?'مثال: مستلزمات المنزل':'مثال: توصيل مستندات'}"></label><button onclick="${categories?'createCategory':'createService'}()">إضافة ${categories?'قسم':'خدمة'}</button></div>`}<div class="catalog-studio-grid">${items.map(c=>{const products=categories?state.products.filter(p=>p.category===c.name):[],image=products.find(p=>p.image)?.image;return `<article class="catalog-studio-card">${categories?`<button type="button" class="catalog-studio-art" style="width:100%;border:0;padding:0;cursor:pointer" data-category="${esc(c.name)}" aria-label="فتح منتجات ${esc(c.name)}" onclick="openAdminCategoryProducts(this.dataset.category)">`:'<div class="catalog-studio-art">'}${image?`<img loading="lazy" decoding="async" src="${esc(image)}" alt="${esc(c.name)}">`:`<svg viewBox="0 0 240 150" role="img" aria-label="${esc(c.name)}"><circle cx="120" cy="75" r="58" fill="#ffdfc0"/><path d="M75 57h90v57H75zM88 57V43h64v14M75 80h90M110 72h20v16h-20" fill="none" stroke="#ae4926" stroke-width="7" stroke-linejoin="round"/><path d="M56 119h128" stroke="#eab18d" stroke-width="5" stroke-linecap="round"/></svg>`}${categories?'</button>':'</div>'}<div class="catalog-studio-body"><span class="tag">${c.active?'ظاهر للعملاء':'مخفي مؤقتًا'}</span><h3>${categories?`<button type="button" class="secondary" data-category="${esc(c.name)}" onclick="openAdminCategoryProducts(this.dataset.category)">${esc(c.name)}</button>`:esc(c.name)}</h3><p>${categories?products.length+' منتج في القسم':'خدمة متاحة من تطبيق العميل'}</p>${categories?`<button type="button" data-category="${esc(c.name)}" onclick="openAdminCategoryProducts(this.dataset.category)">عرض منتجات القسم</button>`:''}${staff?'':`<button class="${c.active?'secondary':''}" onclick="${categories?`toggleCategory(decodeURIComponent('${encodeURIComponent(c.name)}'),${!c.active})`:`toggleService('${c.key}',${!c.active})`}">${c.active?'إخفاء مؤقت':'إظهار للعملاء'}</button>${categories?`<button type="button" class="secondary" style="margin-top:10px" onclick="editCatalogCategory(decodeURIComponent('${encodeURIComponent(c.name)}'),this)">تعديل القسم</button><button class="secondary" style="color:#b42318;border:1px solid #f0c8c3;margin-top:10px" onclick="deleteCatalogCategory(decodeURIComponent('${encodeURIComponent(c.name)}'),this)">حذف القسم ومنتجاته</button>`:''}`}</div></article>`}).join('')||'<div class="empty">لم تتم إضافة عناصر بعد.</div>'}</div></section>`}

function googleMapsSettingsPanel(){return `<section class="card"><div class="admin-section-intro"><span>الخرائط والملاحة</span><h2>ربط خرائط Google</h2><p>خريطة جوجل داخل التطبيق، مع فتح الملاحة على الموبايل.</p></div><p id="google-map-status" role="status">${state.settings.google_maps_browser_key?'مفتاح جوجل محفوظ · اختبر الخريطة للتأكد من التفعيل.':'أضف مفتاح جوجل لتفعيل الخريطة الداخلية.'}</p><label>مفتاح Maps JavaScript API<input id="google-map-key" type="password" autocomplete="off" placeholder="الصق المفتاح هنا" spellcheck="false" dir="ltr"></label><p class="muted">في حساب Google Cloud: فعّل Maps JavaScript API والفوترة، واجعل المفتاح مسموحًا فقط لموقع https://walla3ha.com/* ولخدمة Maps JavaScript API.</p><button onclick="saveGoogleMapsConnection()">حفظ وربط الخريطة</button><button class="secondary" onclick="openAdminPage('admin-map-section')">فتح الخريطة للاختبار</button></section>`}
async function saveGoogleMapsConnection(){const input=$('google-map-key'),statusEl=$('google-map-status'),key=input.value.trim();if(!/^AIza[A-Za-z0-9_-]{35}$/.test(key)){statusEl.textContent='أدخل مفتاح Maps JavaScript API الصحيح من جوجل.';return}statusEl.textContent='جارٍ حفظ الربط…';try{await featureAPI('maps-settings',{browser_key:key});googleMapsReadyPromise=null;input.value='';await refresh(true);$('google-map-status').textContent='تم حفظ المفتاح. افتح الخريطة للاختبار؛ يلزم تفعيل الفوترة والخدمة في حساب جوجل.'}catch(e){if(statusEl.isConnected)statusEl.textContent=e.message}}


const adminNavigation=[
['admin-overview','الرئيسية','grid','نظرة عامة'],
['admin-orders','الطلبات','orders','التشغيل والمتابعة'],['admin-driver-list','الطيارون','drivers','التشغيل والمتابعة'],['admin-map-section','التتبع المباشر','map','التشغيل والمتابعة'],['admin-driver-shifts','الشيفتات وصور الهوية','clock','التشغيل والمتابعة'],
['admin-banner-offers','العروض','spark','المتجر والكتالوج'],['admin-merchants','المحلات والمطاعم','store','المتجر والكتالوج'],['admin-store-groups','مجموعات المحلات','grid','المتجر والكتالوج'],['admin-products','إدارة المنتجات','box','المتجر والكتالوج'],['admin-product-import','استيراد المنتجات','upload','المتجر والكتالوج'],['admin-categories','أقسام المنتجات','grid','المتجر والكتالوج'],['admin-services','الخدمات','spark','المتجر والكتالوج'],
['admin-daily','التقرير اليومي','chart','المالية والتسعير'],['admin-activity','الحركات والسجل','activity','المالية والتسعير'],['admin-shop-ledger','محفظة المحلات','store','المالية والتسعير'],['admin-wallets','محافظ الطيارين','wallet','المالية والتسعير'],['admin-delivery-rate','تسعير التوصيل والمشاوير','route','المالية والتسعير'],['admin-transport-fees','التنقلات','route','المالية والتسعير'],['admin-commission','عمولات ولعه','percent','المالية والتسعير'],['admin-payment','حسابات استقبال الدفع','card','المالية والتسعير'],
['admin-ratings','التقييمات والشكاوى','star','العلاقات والإدارة'],['admin-customers','العملاء','drivers','العلاقات والإدارة'],['admin-featured','العملاء والطيارون المميزون','award','العلاقات والإدارة'],['admin-support','طلبات الدعم','support','العلاقات والإدارة'],['admin-team','الفريق والصلاحيات','team','العلاقات والإدارة'],['admin-settings','الإعدادات','settings','العلاقات والإدارة']
].map(([id,label,icon,group])=>({id,label,icon,group}));
function adminIcon(name){const paths={grid:'<rect x="3" y="3" width="7" height="7" rx="2"/><rect x="14" y="3" width="7" height="7" rx="2"/><rect x="3" y="14" width="7" height="7" rx="2"/><rect x="14" y="14" width="7" height="7" rx="2"/>',orders:'<rect x="5" y="4" width="14" height="17" rx="2"/><path d="M9 4V2h6v2M9 10h6M9 14h6M9 18h3"/>',drivers:'<circle cx="12" cy="7" r="4"/><path d="M4 21v-3a8 8 0 0 1 16 0v3M8 21v-4m8 4v-4"/>',map:'<path d="m3 6 6-3 6 3 6-3v15l-6 3-6-3-6 3Zm6-3v15m6-12v15"/>',clock:'<circle cx="12" cy="12" r="9"/><path d="M12 7v5l3 2"/>',store:'<path d="M3 10 5 3h14l2 7M4 13v8h16v-8M9 21v-7h6v7M3 10a3 3 0 0 0 6 0 3 3 0 0 0 6 0 3 3 0 0 0 6 0Z"/>',box:'<path d="m12 2 9 5v10l-9 5-9-5V7Zm0 10 9-5M3 7l9 5v10M7 4l10 6"/>',upload:'<path d="M12 16V3m-5 5 5-5 5 5M4 15v6h16v-6"/>',spark:'<path d="m12 3 3 6 6 3-6 3-3 6-3-6-6-3 6-3Z"/>',chart:'<path d="M4 3v18h17M8 17v-5m5 5V7m5 10v-8"/>',activity:'<path d="M2 12h5l3-8 4 16 3-8h5"/>',wallet:'<rect x="3" y="5" width="18" height="15" rx="3"/><path d="M3 8V5l14-3v3m4 7h-6v4h6"/>',route:'<circle cx="5" cy="5" r="2"/><circle cx="19" cy="19" r="2"/><path d="M7 5h9a4 4 0 0 1 0 8H8a3 3 0 0 0 0 6h9"/>',percent:'<path d="m5 19 14-14"/><circle cx="6" cy="6" r="3"/><circle cx="18" cy="18" r="3"/>',card:'<rect x="2" y="4" width="20" height="16" rx="3"/><path d="M2 9h20M6 15h4"/>',star:'<path d="m12 3 3 6 7 1-5 5 1 7-6-3-6 3 1-7-5-5 7-1Z"/>',award:'<circle cx="12" cy="8" r="5"/><path d="m8 12-2 10 6-3 6 3-2-10"/>',support:'<path d="M4 14v-3a8 8 0 0 1 16 0v3M4 11H2v7h4v-7Zm16 0h2v7h-4v-7Zm0 7v3h-7"/>',team:'<circle cx="9" cy="7" r="3"/><path d="M2 21v-3a7 7 0 0 1 14 0v3M16 4a3 3 0 0 1 0 6m2 4a6 6 0 0 1 4 6"/>',settings:'<circle cx="12" cy="12" r="4"/><path d="m9 3 1-2h4l1 2 3 2 2 1 2 4-1 2v3l-2 3-3 2-2 2h-4l-2-2-3-2-2-3v-3l-1-2 2-4 2-1Z"/>',search:'<circle cx="10" cy="10" r="6"/><path d="m15 15 6 6"/>',close:'<path d="m6 6 12 12M6 18 18 6"/>',menu:'<path d="M3 6h18M3 12h18M3 18h18"/>',refresh:'<path d="M20 8a9 9 0 1 0 1 7M20 3v5h-5"/>',bell:'<path d="M18 8a6 6 0 0 0-12 0c0 8-3 8-3 10h18c0-2-3-2-3-10M9 21h6"/>',arrow:'<path d="M19 12H5m6-6-6 6 6 6"/>',flame:'<path d="M13 2c1 7 7 7 7 13a8 8 0 0 1-16 0c0-4 3-6 5-8-1 5 1 6 2 6 3-2 3-6 2-11Z"/>'};return `<svg viewBox="0 0 24 24" width="22" height="22" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${paths[name]||paths.grid}</svg>`}
function toggleAdminMenu(open){document.body.classList.toggle('admin-menu-visible',open);document.querySelector('.admin-menu-open')?.setAttribute('aria-expanded',String(open))}
function filterAdminNavigation(value){const q=value.trim().replace(/[أإآ]/g,'ا').toLowerCase();let total=0;document.querySelectorAll('.admin-nav-group').forEach(group=>{let visible=0;group.querySelectorAll('[data-nav-label]').forEach(button=>{button.hidden=!button.dataset.navLabel.replace(/[أإآ]/g,'ا').toLowerCase().includes(q);if(!button.hidden)visible++});group.hidden=!visible;total+=visible});const empty=document.querySelector('.admin-nav-empty');if(empty)empty.hidden=!!total}
function adminViewOrders(filter){orderFilter=filter;openAdminPage('admin-orders')}
document.addEventListener('keydown',event=>{if(event.key==='Escape')toggleAdminMenu(false)});

function adminEmptyPanel(icon,title,detail){return `<div class="admin-empty-panel">${adminIcon(icon)}<h3>${title}</h3><p>${detail}</p></div>`}
function adminPolishedPage(current,content){const descriptions={
'admin-banner-offers':'حذف عرض منشور يطبّق فور تأكيد الحذف. لحفظ الإضافات والتعديلات والترتيب، اضغط نشر العروض.',
'admin-orders':'تابع حالة الطلبات، راجع التفاصيل ووزّع المهام على الطيارين.',
'admin-driver-list':'حسابات الطيارين وصورهم ومركباتهم وسجل مشاويرهم في مكان واحد.',
'admin-driver-shifts':'راجع صور بداية الشيفت والصورة الثانية، ثم أكد الهوية أو اتخذ الإجراء المناسب.',
'admin-map-section':'تابع مواقع الطلبات وآخر موقع شاركه كل طيار على الخريطة.',
'admin-merchants':'أضف المحلات والمطاعم والصيدليات وحدد أماكن استلام المنتجات.',
'admin-store-groups':'اختار المحلات اللي تظهر مع بعض في أقسام تطبيق العميل.',
'admin-products':'راجع صور المنتجات والأسعار والكميات وحالة النشر للعميل.',
'admin-product-import':'نزّل ملف المنتجات، عدّل بياناته ثم ارفع ملف CSV أو Excel لمراجعة التحديثات.',
'admin-categories':'رتّب أقسام الكتالوج وتحكم في ظهورها داخل تطبيق العميل.',
'admin-services':'تحكم في الخدمات التي تظهر للعملاء وحالة تشغيل كل خدمة.',
'admin-shop-ledger':'اختار شهرًا وراجع طلبات كل محل حسب تاريخ إنشائها بتوقيت القاهرة وحالتها الحالية.',
'admin-daily':'اختار يومًا لمراجعة طلباته وحساباته وحركة الطيارين والعملاء.',
'admin-activity':'ابحث عن طيار أو عميل أو عملية، وراجع سجل الحركات والتسويات.',
'admin-wallets':'راجع أرصدة الطيارين وعهدة الكاش والتسويات من الصفحة المحمية.',
'admin-transport-fees':'الرسوم تُضاف لكل محل بعد الأول. المحلات لازم تكون في نفس المنطقة وفي حدود ١ كم بين كل محلين.',
'admin-delivery-rate':'حدد تعريفة التوصيل والمشاوير والمسافة الأساسية لكل مركبة.',
'admin-commission':'راجع حصة ولعه وحدد نسبة كل خدمة أو مركبة.',
'admin-payment':'حدّث أرقام وحسابات استقبال تحويلات المحفظة وإنستاباي.',
'admin-ratings':'راجع آراء العملاء والطيارين والشكاوى المسجلة على الطلبات.',
'admin-featured':'تابع العملاء والطيارين المميزين وأدر الخصومات والمكافآت.',
'admin-support':'راجع رسائل الدعم وتابع الردود من مكان واحد.',
'admin-team':'نظم حسابات فريق العمل وحدد الأقسام المسموح لهم بعرضها.',
'admin-settings':'بيانات التواصل والدفع واسترداد الحساب والخرائط.'};
const originalIntro=content.match(/<div class="admin-section-intro">([\s\S]*?)<\/div>/);let description=descriptions[current.id]||'';if(originalIntro){const paragraph=originalIntro[1].match(/<p>([\s\S]*?)<\/p>/);if(paragraph)description=paragraph[1];content=content.replace(originalIntro[0],'')}
return `<div class="admin-page-banner"><div class="admin-page-banner-copy"><span class="admin-eyebrow">${current.group}</span><h2>${current.label}</h2><p>${description}</p></div><span class="admin-page-banner-icon">${adminIcon(current.icon)}</span></div><div class="admin-section-body">${content}</div>`}

// Orders workspace: presentation only; existing action and map APIs are retained.
let adminOrderQuery='',adminOrderDate='';
function adminOrderTone(o){return o.status==='delivered'?'done':o.status==='cancelled'?'cancelled':'active'}
function adminOrderType(o){return {products:'طلب منتجات',delivery:'توصيل أغراض',ride:'مشوار',custom:'خدمة إضافية'}[o.kind]||'طلب'}
function adminOrderDateText(value){const d=new Date(value);return value&&Number.isFinite(d.getTime())?d.toLocaleString('ar-EG',{timeZone:'Africa/Cairo',dateStyle:'medium',timeStyle:'short'}):'التاريخ غير مسجل'}
function adminOrderDay(value){const d=new Date(value);if(!value||!Number.isFinite(d.getTime()))return '';const parts=new Intl.DateTimeFormat('en-CA',{timeZone:'Africa/Cairo',year:'numeric',month:'2-digit',day:'2-digit'}).formatToParts(d);return ['year','month','day'].map(k=>parts.find(p=>p.type===k).value).join('-')}
function filteredAdminOrders(){const q=normalizeAdminOrderSearch(adminOrderQuery);return state.orders.filter(o=>(orderFilter==='الكل'||(orderFilter==='المنتهية'?['delivered','cancelled','returned'].includes(o.status):orderFilter==='تحتاج مراجعة'?['new','medicine_review','payment_review','awaiting_quote','quote_pending'].includes(o.status):!['delivered','cancelled','returned'].includes(o.status)))&&(!adminOrderDate||adminOrderDay(o.created_at)===adminOrderDate)&&(!q||adminOrderMatchesQuery(o,q))).sort((a,b)=>Number(b.id)-Number(a.id))}
function adminOrderMatchesQuery(order,query){const driver=state.drivers?.find(d=>String(d.id)===String(order.driver_id)),q=normalizeAdminOrderSearch(query),text=[displayOrderNumber(order),order.customer,order.phone,order.driver_name,order.driver_phone,driver?.name,driver?.phone,order.recipient_name,order.recipient_phone,order.sender_name,order.sender_phone,order.area,order.address,order.merchant_name].map(normalizeAdminOrderSearch).join(' ');if(text.includes(q))return true;if(!/^[+\d\s().-]+$/.test(q))return false;const digits=q.replace(/\D/g,'');if(!digits)return false;const phone=value=>normalizeAdminOrderSearch(value).replace(/\D/g,'').replace(/^(?:0020|20)(?=1\d{9}$)/,'0'),needle=phone(q);return [order.phone,order.driver_phone,driver?.phone,order.recipient_phone,order.sender_phone].some(value=>phone(value).includes(needle))}
function normalizeAdminOrderSearch(s){return String(s||'').toLowerCase().replace(/[أإآ]/g,'ا').replace(/ى/g,'ي').replace(/[ًٌٍَُِّْـ]/g,'').replace(/[٠-٩]/g,c=>'٠١٢٣٤٥٦٧٨٩'.indexOf(c)).trim()}
function refreshAdminOrders(){const box=$('admin-orders-results');if(box)box.innerHTML=adminOrdersResults();enforceStaffReadOnly()}
function adminOrdersResults(){const list=filteredAdminOrders();return `<p class="muted" role="status">${list.length} طلب مطابق</p><div class="ao-list">${list.map(adminOrderSummary).join('')||'<div class="card admin-empty-state"><h3>لا توجد طلبات مطابقة</h3><p>جرّب اسمًا آخر أو غيّر التاريخ وحالة الطلب.</p></div>'}</div>`}
function adminOrdersStudio(){installAdminOrdersStyles();const current=state.orders.find(o=>o.id===selectedTripId);return `<div class="admin-section-intro"><span>مركز التشغيل</span><h2>طلباتك، بكل تفاصيلها</h2><p>ابحث عن الطلب، تابع حالته وراجع بياناته من مكان واحد.</p></div>${current?adminOrderDetails(current):''}<section class="card ao-tools"><label>البحث في الطلبات<div class="ao-search">${adminIcon('search')}<input type="search" value="${esc(adminOrderQuery)}" aria-label="ابحث برقم الطلب أو اسم العميل أو هاتفه أو اسم الطيار أو هاتفه" placeholder="رقم الطلب، اسم أو موبايل العميل، اسم أو موبايل الطيار" data-admin-filter oninput="adminOrderQuery=this.value;refreshAdminOrders()"></div></label><label>حالة الطلب<select id="order-filter" data-admin-filter onchange="orderFilter=this.value;refreshAdminOrders()">${options(['الجارية','تحتاج مراجعة','المنتهية','الكل'],orderFilter)}</select></label><label>تاريخ الطلب<input type="date" value="${esc(adminOrderDate)}" data-admin-filter onchange="adminOrderDate=this.value;refreshAdminOrders()"></label><button data-staff-read class="secondary" onclick="adminOrderQuery='';adminOrderDate='';orderFilter='الكل';render()">مسح الفلاتر</button></section><div id="admin-orders-results">${adminOrdersResults()}</div>`}
function adminCancelReason(order){
  if(order.status!=='cancelled')return '';
  const prefix='ألغي الطلب وأعيدت المنتجات للكمية المتاحة · سبب الإلغاء: ';
  const event=(order.events||[]).find(entry=>entry.action?.startsWith(prefix));
  const reason=event?.action.slice(prefix.length).trim();
  return '<p class="ao-cancel-reason"><strong>سبب الإلغاء</strong> · '+esc(reason||'لم يُسجّل سبب لهذا الطلب')+'</p>';
}
function adminOrderSummary(o){return `<article class="card ao-summary"><div class="ao-summary-top"><span class="ao-order-id">طلب #${displayOrderNumber(o)}</span><span class="ao-status ${adminOrderTone(o)}">${esc(orderStatusLabel(o))}</span><span class="muted">${esc(adminOrderDateText(o.created_at))}</span></div>${adminCancelReason(o)}<div class="ao-summary-main"><div><h3>${esc(o.customer||'عميل')} <small>· ${esc(adminOrderType(o))}</small></h3><p>${esc(o.area||'المنطقة غير مسجلة')} · ${esc(o.address||o.destination||'العنوان غير مسجل')}</p><p class="muted">الطيار: ${esc(o.driver_name||'لم يتم التعيين بعد')}</p></div><div class="ao-summary-end"><strong>${money(o.total)}</strong><button data-staff-read onclick="openTrip(${Number(o.id)})">عرض تفاصيل الطلب ${adminIcon('arrow')}</button></div></div></article>`}
function adminOrderDetails(o){installAdminOrdersStyles();const driver=state.drivers?.find(d=>d.id===o.driver_id),row=(label,value)=>`<div class="ao-data"><span>${label}</span><strong>${value}</strong></div>`,pickup=o.merchant_address||o.pickup||'',destination=o.address||o.destination||'',items=o.items||[];return `<section id="trip-details" class="ao-detail"><header class="ao-detail-head"><div><span class="ao-eyebrow">${esc(adminOrderType(o))} · ${esc(o.area||'')}</span><h2>تفاصيل الطلب <b>#${displayOrderNumber(o)}</b></h2><p>${esc(adminOrderDateText(o.created_at))}</p></div><div><span class="ao-status ${adminOrderTone(o)}">${esc(orderStatusLabel(o))}</span><button data-staff-read class="secondary" onclick="selectedTripId=null;render()">العودة للقائمة</button></div></header>${adminCancelReason(o)}${deliveryFailureMarkup(o)}${orderDispatchNote(o)}<div class="ao-detail-grid"><div class="ao-detail-main"><section class="card ao-panel"><h3>${adminIcon('map')} الاستلام والتسليم</h3><div class="ao-stops"><div class="trip-stop"><span class="ao-eyebrow">١ · نقطة الاستلام</span><h3>${esc(o.shop_anywhere?'أي سوبر ماركت قريب':o.merchant_name||o.sender_name||o.customer||'المرسل')}</h3><p>${esc(pickup||'عنوان الاستلام غير مسجل')}</p>${contactLink(o.sender_phone||o.phone)}${o.shop_anywhere?'':navigationLink(o.pickup_lat,o.pickup_lon,pickup,'الاتجاهات إلى الاستلام')}</div><div class="trip-stop"><span class="ao-eyebrow">٢ · نقطة التسليم</span><h3>${esc(o.recipient_name||o.customer||'المستلم')}</h3><p>${esc(destination||'عنوان التسليم غير مسجل')} · ${esc(o.area||'')}</p>${contactLink(o.recipient_phone||o.phone)}${navigationLink(o.latitude,o.longitude,[destination,o.area].filter(Boolean).join(' '),'الاتجاهات إلى التسليم')}${o.latitude==null?'<small class="muted">عنوان يدوي؛ لا توجد نقطة GPS مسجلة.</small>':''}</div></div><div id="trip-route-info" class="pill" aria-live="polite"></div><div id="trip-map" class="map"></div><p class="map-legend">الأزرق: الاستلام · البرتقالي: التسليم · الأخضر: آخر موقع للطيار.</p><button data-staff-read class="secondary" onclick="showMyLocationOnMap('trip-map')">عرض موقعي على الخريطة</button></section><section class="card ao-panel"><h3>${adminIcon('box')} محتويات الطلب</h3>${items.length?`<div class="ao-items">${items.map(i=>`<div><span><strong>${esc(i.name)}</strong><small>${esc(i.quantity)} ${esc(i.unit||'قطعة')} × ${money(i.unit_price)}</small></span><b>${money(Number(i.unit_price)*Number(i.quantity))}</b></div>`).join('')}</div>`:`<p>${esc(o.shipment_type||adminOrderType(o))} ${esc(o.shipment_other||'')}</p>`}${o.vehicle?row('المركبة المطلوبة',esc(o.vehicle)):''}<div class="ao-instructions"><span>تعليمات العميل</span><p>${esc(o.details||'لا توجد تعليمات إضافية')}</p></div></section><section class="card ao-panel"><h3>${adminIcon('clock')} سجل حركة الطلب</h3><ol class="trip-timeline">${(o.events||[]).map(e=>`<li><strong>${esc(e.action)}</strong><small>${esc(adminOrderDateText(e.at))}</small></li>`).join('')||'<li>لا توجد أحداث مسجلة</li>'}</ol></section></div><aside class="ao-detail-side"><section class="card ao-panel"><h3>${adminIcon('drivers')} العميل والطيار</h3>${row('صاحب الحساب',esc(o.customer||'غير مسجل'))}${row('هاتف العميل',contactLink(o.phone))}${row('الطيار المعيّن',esc(o.driver_name||'لم يتم التعيين بعد'))}${driver?row('هاتف الطيار',contactLink(driver.phone)):''}${row('آخر مشاركة موقع',esc(o.driver_location_at?adminOrderDateText(o.driver_location_at):'لا توجد مشاركة'))}</section><section class="card ao-panel"><h3>${adminIcon('wallet')} ملخص الحساب</h3><div class="ao-total"><span>إجمالي الطلب</span><strong>${money(o.total)}</strong></div>${row('رسوم التوصيل',money(o.delivery_fee))}${o.extra_pickup_cents?row('منها رسوم التنقلات',money(o.extra_pickup_cents/100)):''}${pickupStopsMarkup(o)}${o.route_km!=null?row('المسافة المسجلة',esc(o.route_km)+' كم'):''}${row('طريقة الدفع',esc(orderPaymentText(o)))}${row('حالة الدفع',o.payment==='cash'?(o.cash_collected?'تم التحصيل':'بانتظار التحصيل'):o.payment_status==='confirmed'?'مؤكد':'قيد المراجعة')}${row('تسوية الكاش',o.payment!=='cash'?'غير مطلوبة':o.cash_settled?'تمت التسوية':o.cash_collected?'في عهدة الطيار':'لم يُحصّل بعد')}</section><section class="card ao-panel ao-controls"><h3>${adminIcon('activity')} إدارة الطلب</h3>${adminActions(o)||'<p class="muted">لا توجد إجراءات متاحة.</p>'}</section><section class="card ao-panel"><h3>محادثة الطلب</h3><p class="muted">راجع رسائل العميل والطيار المحفوظة لهذا الطلب.</p><button data-staff-read class="secondary" onclick="openOrderArchive(${Number(o.id)})">عرض سجل الشات</button>${orderArchivePanel(o)}</section></aside></div></section>`}
function installAdminOrdersStyles(){if($('admin-orders-styles'))return;const style=document.createElement('style');style.id='admin-orders-styles';style.textContent=`
.ao-detail,.ao-list,.ao-tools{font-family:Cairo,Tahoma,system-ui,sans-serif;font-size:16px;line-height:1.8;color:#263448}.ao-tools{display:grid;grid-template-columns:2fr 1fr 1fr auto;gap:16px;align-items:end}.ao-tools label{min-width:0;margin:0}.ao-search{display:flex;align-items:center;gap:9px;border:1px solid #dce3ec;border-radius:12px;padding-inline:12px;background:white}.ao-search svg{width:20px;color:#8793a4;flex-shrink:0}.ao-search input{border:0!important;margin:0;min-width:0;box-shadow:none!important}.ao-list{display:grid;gap:14px}.ao-summary{margin:0!important;padding:22px!important;border:1px solid #e4e9f0!important;box-shadow:0 5px 20px #1d2d4506}.ao-summary-top,.ao-summary-main{display:flex;align-items:center;gap:14px;flex-wrap:wrap}.ao-summary-top{padding-bottom:14px;border-bottom:1px solid #edf0f4;font-size:14px}.ao-order-id{font-weight:800;color:#293b52}.ao-summary-main{justify-content:space-between;padding-top:14px}.ao-summary-main h3{margin:0;font-size:19px}.ao-summary-main small{font-weight:500;color:#6c788a;font-size:14px}.ao-summary-main p{margin:5px 0}.ao-summary-end{display:grid;gap:8px;justify-items:end}.ao-summary-end>strong{font-size:23px}.ao-summary-end button{display:flex;gap:8px;align-items:center}.ao-summary-end svg{width:18px}.ao-status{display:inline-flex;border-radius:100px;padding:6px 14px;font-size:14px;font-weight:800;background:#fff0df;color:#a04e13}.ao-status.done{background:#e4f6ed;color:#167149}.ao-status.cancelled{background:#feecec;color:#ac3434}.ao-detail{margin-bottom:28px;scroll-margin-top:20px}.ao-detail-head{position:static!important;display:flex;justify-content:space-between;align-items:center;gap:20px;background:linear-gradient(120deg,#192a3f,#304961)!important;color:white!important;padding:28px!important;border-radius:22px;margin-bottom:20px}.ao-detail-head h2{font-size:28px!important;color:white!important;margin:5px 0}.ao-detail-head h2 b{color:#ffad70}.ao-detail-head p{margin:0;color:#d1dce8}.ao-detail-head>div:last-child{display:grid;gap:12px;justify-items:end}.ao-eyebrow{color:#b35423;font-size:14px;font-weight:800}.ao-detail-head .ao-eyebrow{color:#ffb984}.ao-detail-grid{display:grid;grid-template-columns:minmax(0,1.7fr) minmax(280px,1fr);gap:20px}.ao-detail-main,.ao-detail-side{min-width:0;display:flex;flex-direction:column;gap:18px}.ao-panel{margin:0!important;padding:23px!important;border:1px solid #e4e9f0!important;border-radius:20px!important}.ao-panel>h3{display:flex;align-items:center;gap:10px;font-size:19px!important;margin:0 0 20px!important}.ao-panel>h3 svg{width:21px;color:#d96427}.ao-stops{display:grid;grid-template-columns:1fr 1fr;gap:14px}.ao-stops .trip-stop{background:#f8fafc;border:1px solid #e5eaf1;border-radius:16px;padding:18px;min-width:0;overflow-wrap:anywhere}.ao-stops .trip-stop:last-child{background:#fff8f2;border-color:#f7e5d6}.ao-stops h3{font-size:18px}.ao-stops .route-link{display:block;margin-top:10px;font-size:14px}.ao-stops small{display:block}.ao-items>div{display:flex;justify-content:space-between;gap:14px;padding:13px 0;border-bottom:1px solid #edf0f4}.ao-items small{display:block;color:#6b7888}.ao-instructions{background:#f7f9fc;border-radius:12px;padding:14px;margin-top:18px}.ao-instructions span{font-size:14px;color:#68758a}.ao-instructions p{margin:4px 0;white-space:pre-wrap;overflow-wrap:anywhere}.ao-data{display:flex;justify-content:space-between;gap:16px;padding:11px 0;border-bottom:1px solid #edf0f4;font-size:15px;overflow-wrap:anywhere}.ao-data>span{color:#69778b;flex-shrink:0}.ao-data strong{text-align:left;font-weight:600;min-width:0}.ao-data a{direction:ltr;display:inline-block}.ao-total{background:#fff2e7;border-radius:15px;padding:18px;margin-bottom:12px;display:flex;flex-direction:column;gap:4px;color:#a54517}.ao-total strong{font-size:30px}.ao-controls .stack{display:grid;gap:10px}.ao-controls button{width:100%;min-height:46px}.ao-detail .trip-timeline{padding-inline-start:24px}.ao-detail .trip-timeline li{padding:10px 4px}.ao-detail .trip-timeline small{display:block;color:#748196;font-size:14px}.ao-panel .map{border-radius:15px;margin-top:16px}.ao-detail button{min-height:44px}.ao-detail-head button{background:#ffffff1a;color:white;border:1px solid #ffffff40}.ao-detail p,.ao-summary p{overflow-wrap:anywhere}@media(max-width:1000px){.ao-tools{grid-template-columns:1fr 1fr}.ao-detail-grid{grid-template-columns:1fr}.ao-detail-side{display:grid;grid-template-columns:1fr 1fr;align-items:start}}@media(max-width:600px){.ao-tools,.ao-stops,.ao-detail-side{grid-template-columns:1fr}.ao-detail-head{align-items:flex-start;flex-direction:column;padding:22px!important}.ao-detail-head>div:last-child{display:flex;flex-wrap:wrap;align-items:center}.ao-panel{padding:17px!important}.ao-summary-end{width:100%;display:flex;justify-content:space-between;align-items:center;gap:12px}.ao-summary-top{gap:8px}.ao-summary-top>.muted{width:100%}.ao-detail-head h2{font-size:24px!important}.ao-data{gap:10px}.ao-summary{padding:17px!important}}
`;document.head.append(style)}

function installAdminAuthStyles(){if(document.getElementById('admin-auth-styles'))return;const style=document.createElement('style');style.id='admin-auth-styles';style.textContent=`body:has(.admin-auth-shell){background:#eef1f6;color:#18243b}body:has(.admin-auth-shell)>header{display:none}body:has(.admin-auth-shell) main{max-width:1240px;padding:38px 24px;min-height:100dvh;display:grid;align-items:center}.admin-auth-shell{display:grid;grid-template-columns:1.05fr 1fr;min-height:730px;background:#fff;border:1px solid #dfe5ee;border-radius:30px;overflow:hidden;box-shadow:0 28px 90px #17243b12}.admin-auth-story{position:relative;overflow:hidden;padding:42px;color:#fff;background:radial-gradient(ellipse at 0% 100%,#ae4b2344,transparent 60%),linear-gradient(145deg,#14233c,#0b1425);display:flex;flex-direction:column;justify-content:space-between}.admin-auth-brand{display:flex;gap:14px;align-items:center}.admin-auth-brand>span{display:grid;place-items:center;width:54px;height:54px;border:1px solid #fb9b5b66;border-radius:17px;background:#f175241c;color:#ff9b58}.admin-auth-shell svg{width:23px;height:23px;fill:none;stroke:currentColor;stroke-width:1.7;stroke-linecap:round;stroke-linejoin:round;flex-shrink:0}.admin-auth-brand strong{font-size:32px;line-height:1.2}.admin-auth-brand small{display:block;font-size:12px;font-weight:400;letter-spacing:.3px;color:#afbdd2;margin-top:7px}.admin-auth-story-copy{padding-top:55px}.admin-auth-eyebrow{color:#ffad78;font-size:14px}.admin-auth-story h1{font-size:clamp(35px,4vw,49px);line-height:1.5;margin:15px 0}.admin-auth-story-copy>p{color:#bdc9db;font-size:16px;max-width:350px;line-height:1.95}.admin-auth-visual{height:205px;position:relative;margin-top:24px}.admin-auth-orbit{position:absolute;left:calc(50% - 75px);top:24px;width:150px;height:150px;border:1px solid #f6965c33;border-radius:50%;display:grid;place-items:center;box-shadow:0 0 0 22px #f6965c06,0 0 0 45px #f6965c04;background:radial-gradient(#ec78291c,transparent)}.admin-auth-orbit svg{width:65px;height:65px;color:#ff9a52}.auth-float{position:absolute;display:flex;align-items:center;gap:10px;padding:12px 17px;background:#1d2c43;border:1px solid #ffffff1a;border-radius:13px;font-size:13px;box-shadow:0 12px 24px #0002}.auth-float svg{color:#ffae77;width:20px}.auth-float-one{top:2px;right:0}.auth-float-two{top:80px;left:0}.auth-float-three{bottom:0;right:20px}.admin-auth-story-footer{font-size:12px;color:#96a7c0;margin:32px 0 0}.admin-auth-content{padding:64px 48px 30px;display:flex;flex-direction:column;justify-content:center}.admin-auth-form{width:100%;max-width:380px;margin:auto}.admin-auth-kicker{color:#bb5429;font-size:14px;font-weight:700}.admin-auth-form h2{font-size:32px;margin:10px 0;color:#18243b}.admin-auth-form>p{color:#6c788b;font-size:15px;line-height:1.9;margin-bottom:28px}.admin-auth-form label{display:block;font-weight:700;font-size:15px;margin:20px 0 9px;color:#344258}.admin-auth-form input,.admin-auth-form select{font:inherit;font-size:16px;border:1px solid #dbe2ec;border-radius:12px;background:#fafbfd;min-height:54px;width:100%;padding:12px 15px;box-sizing:border-box;color:#18243b}.admin-auth-form input:focus,.admin-auth-form select:focus{outline:3px solid #f4782625;border-color:#e57d47}.admin-auth-input{position:relative}.admin-auth-input>svg{position:absolute;right:15px;top:16px;color:#8c99ad}.admin-auth-input input{padding-right:47px}.admin-auth-form .password-visibility-wrap{display:block;width:100%}.admin-auth-form .password-visibility-toggle{background:transparent;color:#61728b;min-width:42px;min-height:42px;font-size:17px}.admin-auth-forgot{display:block;background:transparent;color:#b14b23;font-size:14px;padding:12px 0;margin:0;border:0;box-shadow:none}.admin-auth-submit{width:100%;display:flex;justify-content:center;gap:20px;align-items:center;background:linear-gradient(105deg,#db612e,#f58b42);border:0;border-radius:12px;min-height:54px;color:#fff;font:inherit;font-weight:800;box-shadow:0 8px 18px #dc692c25;margin:15px 0}.admin-auth-submit:disabled{opacity:.65;cursor:wait}.admin-auth-form .secondary{margin-top:12px}.admin-auth-security{display:flex;justify-content:center;gap:8px;align-items:center;margin-top:24px;color:#79869b;font-size:12px}.admin-auth-security svg{width:17px}.admin-auth-footer{text-align:center;font-size:12px;color:#8993a5;line-height:1.8;margin:40px 0 0}.admin-auth-shell button:focus-visible{outline:3px solid #d97b42;outline-offset:3px}@media(max-width:850px){.admin-auth-shell{grid-template-columns:1fr;min-height:auto}.admin-auth-story{padding:28px}.admin-auth-story-copy{padding-top:24px}.admin-auth-story h1{font-size:30px}.admin-auth-story h1 br{display:none}.admin-auth-visual,.admin-auth-story-footer{display:none}.admin-auth-story-copy>p{max-width:none;font-size:14px}.admin-auth-content{padding:34px 25px}.admin-auth-form{max-width:480px}body:has(.admin-auth-shell) main{padding:18px 12px}.admin-auth-form h2{font-size:27px}.admin-auth-footer{margin-top:28px}}`;document.head.append(style)}
function adminLoginFrame(content){return `<section class="admin-auth-shell"><aside class="admin-auth-story"><div class="admin-auth-brand"><span>${adminIcon('flame')}</span><strong>ولعه<small>مركز الإدارة والتشغيل</small></strong></div><div class="admin-auth-story-copy"><span class="admin-auth-eyebrow">كل التفاصيل. رؤية واحدة.</span><h1>إدارة أذكى،<br>وانطلاقة أقوى.</h1><p>طلباتك، طيارينك، ومحلاتك… كل شغلك بين إيديك، بوضوح وسهولة.</p><div class="admin-auth-visual" aria-hidden="true"><div class="admin-auth-orbit">${adminIcon('flame')}</div><span class="auth-float auth-float-one">${adminIcon('orders')} متابعة الطلبات</span><span class="auth-float auth-float-two">${adminIcon('map')} إدارة التشغيل</span><span class="auth-float auth-float-three">${adminIcon('chart')} رؤية أوضح لأعمالك</span></div></div><p class="admin-auth-story-footer">ولعه · شغلك كله في مكان واحد</p></aside><div class="admin-auth-content">${content}<p class="admin-auth-footer">دخول مخصص لصاحب المنصة وفريق العمل المصرّح له.</p></div></section>`}
function adminLoginView(){return adminLoginFrame(`<form class="admin-auth-form" onsubmit="event.preventDefault();login()"><span class="admin-auth-kicker">مرحبًا بعودتك</span><h2>تسجيل الدخول</h2><p>سجّل دخولك وتابع يومك من لوحة التحكم.</p><label for="login-phone">اسم المستخدم</label><div class="admin-auth-input">${adminIcon('drivers')}<input id="login-phone" autocomplete="username" required placeholder="اكتب اسم المستخدم"></div><label for="login-pass">كلمة المرور</label><input id="login-pass" type="password" autocomplete="current-password" required placeholder="اكتب كلمة المرور"><label for="login-security-key">رمز الأمان الخاص</label><input id="login-security-key" type="password" autocomplete="current-password" placeholder="اكتب رمز الأمان الإضافي"><button class="admin-auth-forgot" type="button" onclick="adminForgotPassword()">نسيت كلمة المرور؟</button><button class="admin-auth-forgot" type="button" onclick="adminRecoverSecurityKey()">نسيت رمز الأمان؟</button><button class="admin-auth-submit" type="submit">دخول لوحة التحكم <span aria-hidden="true">←</span></button><div class="admin-auth-security">${adminIcon('settings')}<span>الجلسة تنتهي يوميًا عند منتصف الليل</span></div></form>`)}
let adminSetupCredentials=null;
function adminSecuritySetupView(username,password,question){adminSetupCredentials={username,password};$('app').innerHTML=adminLoginFrame(`<form class="admin-auth-form" onsubmit="event.preventDefault();saveAdminSecurityKey(false)"><span class="admin-auth-kicker">خطوة حماية إضافية</span><h2>تأمين حسابك</h2><p>${question?'أكد إجابة الاسترداد المسجلة، ثم اختر رمز أمان خاصًا بك لا يقل عن 12 حرفًا.':'أضف سؤالًا وإجابة للاسترداد، ثم اختر رمز أمان خاصًا بك. احتفظ بالإجابة والرمز في مكان آمن.'}</p>${question?`<label id="admin-security-question">${esc(question)}</label>`:'<label for="admin-new-recovery-question">سؤال الاسترداد</label><input id="admin-new-recovery-question" minlength="8" maxlength="180" required placeholder="اكتب سؤالًا تعرف إجابته أنت فقط">'}<label for="admin-security-answer">${question?'إجابة الاسترداد المسجلة':'إجابة سؤال الاسترداد'}</label><input id="admin-security-answer" type="password" autocomplete="off" minlength="3" maxlength="120" required><label for="admin-new-security-key">رمز الأمان الجديد</label><input id="admin-new-security-key" type="password" autocomplete="new-password" minlength="12" required><label for="admin-confirm-security-key">تأكيد رمز الأمان</label><input id="admin-confirm-security-key" type="password" autocomplete="new-password" minlength="12" required><p id="admin-security-status" role="status" aria-live="polite"></p><button class="admin-auth-submit" type="submit">حفظ إعدادات الأمان</button></form>`)}
function adminRecoverSecurityKey(){const username=$('login-phone')?.value.trim()||'';$('app').innerHTML=adminLoginFrame(`<form class="admin-auth-form" onsubmit="event.preventDefault();saveAdminSecurityKey(true)"><span class="admin-auth-kicker">استعادة رمز الأمان</span><h2>تعيين رمز جديد</h2><p>يلزم اسم المستخدم وكلمة المرور وإجابة الاسترداد المسجلة على الحساب.</p><label for="admin-security-username">اسم المستخدم</label><input id="admin-security-username" autocomplete="username" required value="${esc(username)}"><label for="admin-security-password">كلمة المرور الحالية</label><input id="admin-security-password" type="password" autocomplete="current-password" required><button type="button" class="secondary" onclick="loadAdminSecurityQuestion(this)">عرض سؤال الاسترداد</button><p id="admin-security-status" role="status" aria-live="polite"></p><div id="admin-security-recovery-fields" hidden><label id="admin-security-question"></label><label for="admin-security-answer">إجابة الاسترداد</label><input id="admin-security-answer" type="password" autocomplete="off"><label for="admin-new-security-key">رمز الأمان الجديد</label><input id="admin-new-security-key" type="password" autocomplete="new-password" minlength="12"><label for="admin-confirm-security-key">تأكيد رمز الأمان</label><input id="admin-confirm-security-key" type="password" autocomplete="new-password" minlength="12"><button class="admin-auth-submit" type="submit">حفظ الرمز الجديد</button></div><button class="admin-auth-forgot" type="button" onclick="render()">رجوع</button></form>`)}
async function loadAdminSecurityQuestion(button){const username=$('admin-security-username').value.trim(),status=$('admin-security-status');if(!username){status.textContent='اكتب اسم المستخدم أولًا.';return}button.disabled=true;try{const result=await featureAPI('auth/admin-recovery-question',{username});$('admin-security-question').textContent=result.question;$('admin-security-recovery-fields').hidden=false;$('admin-security-answer').focus();status.textContent=''}catch(e){status.textContent=e.message}finally{button.disabled=false}}
async function saveAdminSecurityKey(recovery){const status=$('admin-security-status');let username,password;if(recovery){username=$('admin-security-username').value.trim();password=$('admin-security-password').value}else{username=adminSetupCredentials?.username;password=adminSetupCredentials?.password}const key=$('admin-new-security-key').value,confirm=$('admin-confirm-security-key').value;if(key.length<12||key!==confirm){status.textContent='اجعل الرمز 12 حرفًا على الأقل، وأكد نفس القيمة.';return}const button=document.querySelector('.admin-auth-submit');button.disabled=true;status.textContent='جارٍ التحقق والحفظ…';try{await featureAPI('auth/admin-security/setup',{username,password,security_question:$('admin-new-recovery-question')?.value||'',recovery_answer:$('admin-security-answer').value,security_key:key,confirm_security_key:confirm});adminSetupCredentials=null;render();alert('تم حفظ رمز الأمان. سجّل الدخول الآن باستخدام كلمة المرور ورمز الأمان.')}catch(e){status.textContent=e.message;button.disabled=false}}
function adminForgotPassword(){authChallenge='';$('app').innerHTML=adminLoginFrame(`<form class="admin-auth-form" onsubmit="event.preventDefault();resetAdminPassword()"><span class="admin-auth-kicker">استعادة الوصول</span><h2>نسيت كلمة المرور؟</h2><p>أجب عن السؤال السري الذي حفظته مسبقًا لتعيين كلمة مرور جديدة، بدون رسائل أو اشتراكات.</p><label for="admin-reset-username">اسم المستخدم</label><input id="admin-reset-username" autocomplete="username" required oninput="$('admin-question-fields').hidden=true;$('admin-reset-question').textContent='' "><button class="secondary" type="button" onclick="loadAdminRecoveryQuestion(this)">عرض سؤال الاسترداد</button><p id="admin-reset-status" role="status" aria-live="polite"></p><div id="admin-question-fields" hidden><label id="admin-reset-question" for="admin-reset-answer"></label><input id="admin-reset-answer" type="password" autocomplete="off"><label for="admin-reset-pass">كلمة المرور الجديدة</label><input id="admin-reset-pass" type="password" autocomplete="new-password" minlength="10"><label for="admin-reset-confirm">تأكيد كلمة المرور</label><input id="admin-reset-confirm" type="password" autocomplete="new-password" minlength="10"><button class="admin-auth-submit" type="submit">تغيير كلمة المرور</button></div><button class="admin-auth-forgot" type="button" onclick="render()">رجوع لتسجيل الدخول</button></form>`);paintSupport()}
async function loadAdminRecoveryQuestion(button){const username=$('admin-reset-username').value.trim(),status=$('admin-reset-status');if(!username){status.textContent='اكتب اسم المستخدم أولًا.';return}button.disabled=true;status.textContent='جارٍ عرض السؤال…';try{const result=await featureAPI('auth/admin-recovery-question',{username});if($('admin-reset-username')?.value.trim()!==username)return;$('admin-reset-question').textContent=result.question;$('admin-question-fields').hidden=false;$('admin-reset-answer').value='';status.textContent='';$('admin-reset-answer').focus()}catch(e){status.textContent=e.message}finally{button.disabled=false}}
async function resetAdminPassword(){const status=$('admin-reset-status');if($('admin-question-fields').hidden){status.textContent='اعرض سؤال الاسترداد أولًا.';return}const password=$('admin-reset-pass').value,confirm=$('admin-reset-confirm').value;if(password.length<10||password!==confirm){status.textContent='اكتب كلمة مرور من 10 أحرف على الأقل وأكدها بنفس القيمة.';return}const button=document.querySelector('.admin-auth-submit');button.disabled=true;status.textContent='جارٍ التحقق من الإجابة…';try{await featureAPI('auth/admin-recover',{username:$('admin-reset-username').value.trim(),recovery_answer:$('admin-reset-answer').value,password,confirm_password:confirm});render();alert('تم تغيير كلمة المرور. سجّل الدخول بكلمة المرور الجديدة.')}catch(e){status.textContent=e.message}finally{button.disabled=false}}
function adminRecoverySettings(){return `<section class="card"><h3>سؤال استرداد كلمة المرور</h3><p>اختار سؤالًا وإجابة سرية تعرفها أنت. هتستخدمهم من «نسيت كلمة المرور» بدون رسائل.</p>${state.admin_recovery_question?`<p>السؤال المحفوظ: <strong>${esc(state.admin_recovery_question)}</strong></p>`:'<p class="muted">لم تُعد سؤال الاسترداد بعد. احفظه قبل أن تحتاجه.</p>'}<form onsubmit="event.preventDefault();saveAdminRecoveryQuestion(this)"><label for="admin-security-question">سؤالك السري</label><input id="admin-security-question" minlength="8" maxlength="180" required value="${esc(state.admin_recovery_question||'')}" placeholder="اكتب سؤالًا تعرف إجابته أنت فقط"><label for="admin-security-answer">الإجابة السرية</label><input id="admin-security-answer" type="password" autocomplete="off" minlength="3" maxlength="120" required><label for="admin-security-confirm">تأكيد الإجابة</label><input id="admin-security-confirm" type="password" autocomplete="off" required><label for="admin-security-password">كلمة المرور الحالية لتأكيد الحفظ</label><input id="admin-security-password" type="password" autocomplete="current-password" required><p class="muted">استخدم إجابة يصعب تخمينها، ولا تكتبها داخل السؤال نفسه.</p><p id="admin-security-status" role="status"></p><button type="submit">حفظ سؤال الاسترداد</button></form></section>`}
async function saveAdminRecoveryQuestion(form){const button=form.querySelector('button[type=submit]'),status=$('admin-security-status');button.disabled=true;status.textContent='جارٍ الحفظ…';try{const question=$('admin-security-question').value.trim();await featureAPI('account/admin-recovery-question',{question,recovery_answer:$('admin-security-answer').value,confirm_answer:$('admin-security-confirm').value,current_password:$('admin-security-password').value});state.admin_recovery_question=question;form.reset();$('admin-security-question').value=question;status.textContent='تم حفظ سؤال الاسترداد والإجابة السرية بنجاح.'}catch(e){status.textContent=e.message}finally{button.disabled=false}}

async function editCatalogCategory(name,button){if(Array.isArray(state?.staff_permissions))return;const newName=window.prompt('اكتب الاسم الجديد للقسم',name);if(newName===null)return;const cleaned=newName.trim();if(cleaned===name)return;if(cleaned.length<2||cleaned.length>50){alert('اسم القسم يجب أن يكون من 2 إلى 50 حرفًا');return}button.disabled=true;try{await featureAPI('category/update',{name,new_name:cleaned});state.categories=state.categories.map(c=>c.name===name?{...c,name:cleaned}:c);state.products=state.products.map(p=>p.category===name?{...p,category:cleaned}:p);state.merchants=state.merchants.map(m=>m.category===name?{...m,category:cleaned}:m);state.draft_catalog=(state.draft_catalog||[]).map(p=>p.category===name?{...p,category:cleaned}:p);render();alert('تم تعديل اسم القسم إلى «'+cleaned+'»')}catch(e){alert(e.message);if(button.isConnected)button.disabled=false}}
async function deleteCatalogCategory(name,button){if(Array.isArray(state?.staff_permissions))return;const count=state.products.filter(p=>p.category===name).length;const accepted=await appConfirm('سيتم حذف قسم «'+name+'» ومعه '+count+' منتج من الكتالوج. ستبقى تفاصيل الطلبات السابقة محفوظة. هل تريد المتابعة؟',{title:'حذف القسم ومنتجاته',tone:'danger',confirmText:'حذف القسم و'+count+' منتج',cancelText:'إلغاء'});if(!accepted)return;button.disabled=true;button.textContent='جارٍ حذف القسم…';try{const result=await featureAPI('category/delete',{name,confirm_name:name,delete_products:true,expected_count:count});state.categories=state.categories.filter(c=>c.name!==name);state.products=state.products.filter(p=>p.category!==name);state.draft_catalog=(state.draft_catalog||[]).filter(p=>p.category!==name);render();alert('تم حذف قسم «'+name+'» و'+result.deleted_products+' منتج بنجاح.')}catch(e){alert(e.message);if(button.isConnected){button.disabled=false;button.textContent='حذف القسم ومنتجاته'}}}
