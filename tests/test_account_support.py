import base64
import json
import io
import os
import sys
import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import patch
from urllib.error import HTTPError
from urllib.request import Request, urlopen
from urllib.parse import parse_qs

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import server
import account_support as features


class PhoneRegistrationTests(unittest.TestCase):
    def test_customer_registration_requires_matching_whatsapp_code(self):
        self.check_phone_registration('whatsapp')

    def test_customer_registration_requires_matching_sms_code(self):
        self.check_phone_registration('sms')

    def check_phone_registration(self, channel):
        sms = channel == 'sms'
        with tempfile.TemporaryDirectory() as folder, patch.object(server, 'DB', Path(folder) / 'otp.sqlite3'), patch.dict(os.environ, {
            'WALLAHA_ADMIN_PASSWORD': 'whatsapp-test-admin-password',
            'WALLAHA_SMS_REGISTRATION': str(int(sms)),
            'TWILIO_ACCOUNT_SID': 'AC' + '0' * 32,
            'TWILIO_AUTH_TOKEN': 'twilio-test-secret',
            'TWILIO_MESSAGING_SERVICE_SID': 'MG' + '0' * 32,
            'WALLAHA_WHATSAPP_REGISTRATION': str(int(not sms)),
            'WALLAHA_WHATSAPP_PHONE_ID': '12345',
            'WALLAHA_WHATSAPP_TOKEN': 'test-secret',
            'WALLAHA_WHATSAPP_TEMPLATE': 'signup_code',
            'WALLAHA_WHATSAPP_GRAPH_VERSION': 'v25.0',
        }):
            server.init()
            with server.ThreadingHTTPServer(('127.0.0.1', 0), server.Handler) as http:
                client = type('Client', (AccountSupportTests,), {'base': f'http://127.0.0.1:{http.server_port}'})
                thread = threading.Thread(target=http.serve_forever, daemon=True)
                thread.start()
                try:
                    data = {
                        'name': 'عميل واتساب', 'phone': '+201200000337',
                        'password': 'long-test-password', 'confirm_password': 'long-test-password',
                        'recovery_answer': 'إجابة تجريبية',
                    }
                    provider_response = b'{"sid":"SMtest","status":"queued"}' if sms else b'{"messages":[{"id":"wamid.test"}]}'
                    with patch.object(features, 'urlopen', return_value=io.BytesIO(provider_response)) as send:
                        status, result = client.post('register', data)
                    self.assertEqual(status, 200)
                    self.assertNotIn('id', result)
                    request = send.call_args.args[0]
                    if sms:
                        self.assertIn('SMS', result['message'])
                        self.assertEqual(request.host, 'api.twilio.com')
                        message = parse_qs(request.data.decode())
                        self.assertEqual(message['To'], ['+201200000337'])
                        otp = message['Body'][0].split(': ')[1].split('.')[0]
                    else:
                        message = json.loads(request.data)
                        self.assertEqual(message['to'], '201200000337')
                        self.assertEqual(message['template']['language']['code'], 'ar')
                        otp = message['template']['components'][0]['parameters'][0]['text']
                    with server.connect() as db:
                        self.assertIsNone(db.execute('SELECT id FROM users WHERE phone=?', ('01200000337',)).fetchone())
                    verified = dict(data, challenge_id=result['challenge_id'], code=otp)
                    self.assertEqual(client.post('register', dict(verified, code='bad'))[0], 400)
                    self.assertEqual(client.post('register', dict(verified, phone='01200000338'))[0], 400)
                    self.assertEqual(client.post('register', verified)[0], 200)
                    self.assertEqual(client.post('register', verified)[0], 400)
                    with server.connect() as db:
                        customer = db.execute('SELECT verified_phone,recovery_hash FROM users WHERE phone=?', ('01200000337',)).fetchone()
                        self.assertEqual(customer['verified_phone'], '01200000337')
                        self.assertTrue(customer['recovery_hash'])
                finally:
                    http.shutdown()
                    thread.join()


class AccountSupportTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp=tempfile.TemporaryDirectory()
        server.DB=Path(cls.temp.name)/'test.sqlite3'
        os.environ['WALLAHA_ADMIN_PASSWORD']='test-owner-password-123'
        os.environ['WALLAHA_ADMIN_PHONE']='01000000000'
        server.init()
        cls.http=server.ThreadingHTTPServer(('127.0.0.1',0),server.Handler)
        cls.base='http://127.0.0.1:'+str(cls.http.server_port)
        cls.thread=threading.Thread(target=cls.http.serve_forever,daemon=True);cls.thread.start()
        with server.connect() as db:
            cls.customer=server.create_user(db,'عميل اختبار','01000000001','customer','customer-password-123')
            cls.other=server.create_user(db,'عميل آخر','01000000002','customer','customer-password-123')
            cls.driver=server.create_user(db,'طيار اختبار','01000000003','driver','driver-password-123','طيار_تجربة')
            cls.did=db.execute('INSERT INTO drivers(user_id,name,phone,area) VALUES (?,?,?,?)',(cls.driver,'طيار اختبار','01000000003',server.AREAS[0])).lastrowid
            cls.mid=db.execute('INSERT INTO merchants(name,category,area,address,lat,lon) VALUES (?,?,?,?,?,?)',('صيدلية','أدوية',server.AREAS[0],'عنوان الصيدلية',29.85,31.27)).lastrowid
            cls.pid=db.execute('INSERT INTO products(name,category,price,stock,merchant_id,requires_prescription) VALUES (?,?,?,?,?,0)',('دواء اختبار','أدوية',10,10,cls.mid)).lastrowid
        cls.ct=cls.post('login',{'phone':'01000000001','password':'customer-password-123'})[1]['token']
        cls.ot=cls.post('login',{'phone':'01000000002','password':'customer-password-123'})[1]['token']
        cls.dt=cls.post('login',{'phone':'طيار_تجربة','password':'driver-password-123'})[1]['token']
        cls.at=cls.post('admin/login',{'phone':'owner','password':'test-owner-password-123'})[1]['token']

    @classmethod
    def tearDownClass(cls):
        cls.http.shutdown();cls.http.server_close();cls.temp.cleanup()

    @classmethod
    def post(cls,path,data,token=''):
        req=Request(cls.base+'/api/'+path,data=json.dumps(data).encode(),headers={'Content-Type':'application/json',**({'Authorization':'Bearer '+token} if token else {})})
        try:
            with urlopen(req) as r:return r.status,json.load(r)
        except HTTPError as e:return e.code,json.load(e)

    def test_admin_identity_review_blocks_and_restores_driver(self):
        photo='data:image/png;base64,'+base64.b64encode(b'\x89PNG\r\n\x1a\n'+b'x'*60).decode()
        with server.connect() as db:
            uid=server.create_user(db,'مراجعة الهوية','01000000891','driver','identity-password-123','identity_test')
            did=db.execute('INSERT INTO drivers(user_id,name,phone,area) VALUES (?,?,?,?)',(uid,'مراجعة الهوية','01000000891',server.AREAS[0])).lastrowid
        dt=self.post('login',{'phone':'01000000891','password':'identity-password-123'})[1]['token']
        code,result=self.post('driver/shift/start',{'selfie':photo},dt);self.assertEqual(code,200)
        sid=result['shift_id']
        self.assertEqual(self.post('admin/shift/review',{'id':sid,'action':'warn'},dt)[0],403)
        self.assertEqual(self.post('admin/shift/review',{'id':sid,'action':'warn'},self.at)[0],200)
        self.assertEqual(self.post('driver/shift/start',{'selfie':photo},dt)[0],403)
        self.assertEqual(self.post('location',{'lat':29.85,'lon':31.27},dt)[0],403)
        self.assertEqual(self.post('driver/photo',{'photo':photo},dt)[0],403)
        self.assertEqual(self.state_for(dt)['driver_profile']['identity_blocked_shift'],sid)
        self.assertEqual(self.post('admin/shift/review',{'id':sid,'action':'confirm'},self.at)[0],400)
        self.assertEqual(self.post('admin/shift/review',{'id':sid,'action':'restore'},self.at)[0],200)
        self.assertTrue(self.state_for(dt)['shift_required'])
        code,result=self.post('driver/shift/start',{'selfie':photo},dt);self.assertEqual(code,200)
        self.assertNotEqual(result['shift_id'],sid)
        self.assertEqual(self.post('admin/shift/review',{'id':result['shift_id'],'action':'confirm'},self.at)[0],200)
        archived=next(s for s in self.state_for(self.at)['driver_shifts'] if s['id']==result['shift_id'])
        self.assertEqual(archived['review_status'],'confirmed')
        self.assertNotIn('selfie',archived)

    def test_sms_registration_binds_phone_and_is_single_use(self):
        phone='01000000121'
        with patch.object(features,'sms_ready',return_value=True), patch.object(features,'limit'), patch.object(features,'send_sms_code') as send:
            status,response=self.post('auth/send-code',{'phone':'+201000000121','purpose':'register'})
        self.assertEqual(status,200)
        code=send.call_args.args[1]
        data={'name':'اختبار موبايل','phone':'01000000122','password':'mobile-password-123','confirm_password':'mobile-password-123','challenge_id':response['challenge_id'],'code':code}
        self.assertEqual(self.post('register',data)[0],400)
        data['phone']=phone
        self.assertEqual(self.post('register',data)[0],200)
        self.assertEqual(self.post('register',data)[0],400)
        with server.connect() as db:
            self.assertEqual(db.execute('SELECT verified_phone FROM users WHERE phone=?',(phone,)).fetchone()['verified_phone'],phone)
        with patch.object(features,'sms_ready',return_value=True), patch.object(features,'limit'), patch.object(features,'send_sms_code') as send:
            status,response=self.post('auth/send-code',{'phone':phone,'purpose':'reset'})
        self.assertEqual(status,200)
        self.assertEqual(self.post('auth/reset-password',{'challenge_id':response['challenge_id'],'code':send.call_args.args[1],'password':'changed-mobile-password','confirm_password':'changed-mobile-password'})[0],200)

    def test_admin_security_question_recovery(self):
        with server.connect() as db:
            uid=server.create_user(db,'مسؤول استرداد','01000000971','admin','old-admin-password','question_owner')
        token=self.post('admin/login',{'phone':'question_owner','password':'old-admin-password'})[1]['token']
        setup={'question':'ما العبارة السرية الخاصة بي؟','recovery_answer':'عبارة طويلة خاصة','confirm_answer':'عبارة طويلة خاصة','current_password':'old-admin-password'}
        self.assertEqual(self.post('account/admin-recovery-question',setup,self.ct)[0],403)
        bad={**setup,'current_password':'incorrect-password'}
        self.assertEqual(self.post('account/admin-recovery-question',bad,token)[0],403)
        self.assertEqual(self.post('account/admin-recovery-question',setup,token)[0],200)
        with server.connect() as db:
            saved=db.execute('SELECT recovery_hash,recovery_question FROM users WHERE id=?',(uid,)).fetchone()
            self.assertNotEqual(saved['recovery_hash'],setup['recovery_answer'])
            self.assertEqual(saved['recovery_question'],setup['question'])
        code,result=self.post('auth/admin-recovery-question',{'username':'question_owner'})
        self.assertEqual(code,200);self.assertEqual(result['question'],setup['question'])
        reset={'username':'question_owner','recovery_answer':'غلط تماما','password':'new-admin-password','confirm_password':'new-admin-password'}
        self.assertEqual(self.post('auth/admin-recover',reset)[0],400)
        self.assertEqual(self.post('admin/login',{'phone':'question_owner','password':'old-admin-password'})[0],200)
        reset['recovery_answer']='  عبارة   طويلة خاصة  '
        self.assertEqual(self.post('auth/admin-recover',reset)[0],200)
        self.assertEqual(self.post('logout',{},token)[0],401)
        self.assertEqual(self.post('admin/login',{'phone':'question_owner','password':'old-admin-password'})[0],401)
        self.assertEqual(self.post('admin/login',{'phone':'question_owner','password':'new-admin-password'})[0],200)

    def test_admin_security_question_attempt_limit_and_missing_setup(self):
        for i in range(5):
            code,result=self.post('auth/admin-recover',{'username':'unconfigured_owner','recovery_answer':'wrong answer','password':'new-password-123','confirm_password':'new-password-123'})
            self.assertEqual(code,400)
        code,result=self.post('auth/admin-recover',{'username':'unconfigured_owner','recovery_answer':'wrong answer','password':'new-password-123','confirm_password':'new-password-123'})
        self.assertIn('محاولات كثيرة',result['error'])

    def test_delete_category_and_products_preserves_orders_and_other_sections(self):
        name='قسم اختبار الحذف'
        with server.connect() as db:
            db.execute('INSERT INTO categories(name) VALUES (?)',(name,))
            pid=db.execute('INSERT INTO products(name,category,price,stock) VALUES (?,?,?,?)',('منتج للحذف',name,25,7)).lastrowid
            oid=db.execute("INSERT INTO orders(user_id,kind,customer,phone,area,address,payment,payment_status,status,total,created_at) VALUES (?,'products','عميل تاريخي','01000000001',?,'عنوان','cash','confirmed','delivered',25,?)",(self.customer,server.AREAS[0],server.now())).lastrowid
            db.execute('INSERT INTO order_items(order_id,product_id,name,quantity,unit_price) VALUES (?,?,?,?,?)',(oid,pid,'منتج للحذف',1,25))
            untouched=db.execute('SELECT price,stock,active FROM products WHERE id=?',(self.pid,)).fetchone()
        payload={'name':name,'confirm_name':name,'delete_products':True,'expected_count':1}
        self.assertEqual(self.post('category/delete',payload,self.ct)[0],403)
        self.assertEqual(self.post('category/delete',{**payload,'confirm_name':'قسم آخر'},self.at)[0],400)
        self.assertEqual(self.post('category/delete',{**payload,'expected_count':2},self.at)[0],400)
        self.assertTrue(any(c['name']==name for c in self.state_for(self.at)['categories']))
        code,result=self.post('category/delete',payload,self.at)
        self.assertEqual(code,200,result);self.assertEqual(result['deleted_products'],1)
        view=self.state_for(self.at)
        self.assertFalse(any(c['name']==name for c in view['categories']))
        self.assertFalse(any(p['id']==pid for p in view['products']))
        history=next(o for o in view['orders'] if o['id']==oid)
        self.assertEqual(history['items'][0]['name'],'منتج للحذف');self.assertEqual(history['total'],25)
        with server.connect() as db:
            self.assertEqual(tuple(db.execute('SELECT price,stock,active FROM products WHERE id=?',(self.pid,)).fetchone()),tuple(untouched))
            self.assertEqual(db.execute('SELECT COUNT(*) FROM category_deletion_log WHERE category=?',(name,)).fetchone()[0],1)
        self.assertEqual(self.post('category/delete',payload,self.at)[0],400)
        self.assertEqual(self.post('category/create',{'name':name},self.at)[0],200)
        self.assertFalse(any(p['id']==pid for p in self.state_for(self.at)['products']))
        self.assertEqual(self.post('product/update',{'id':pid,'price':25,'stock':7,'active':True},self.at)[0],400)
        server.init()
        with server.connect() as db:
            self.assertEqual(db.execute('SELECT deleted,active FROM products WHERE id=?',(pid,)).fetchone()['deleted'],1)

    def test_delete_empty_category_is_permanent_across_restart(self):
        name='قسم فارغ للحذف'
        self.assertEqual(self.post('category/create',{'name':name},self.at)[0],200)
        data={'name':name,'confirm_name':name,'delete_products':True,'expected_count':0}
        self.assertEqual(self.post('category/delete',data,self.at)[0],200)
        server.init()
        self.assertFalse(any(c['name']==name for c in self.state_for(self.at)['categories']))

    def test_customer_registration_needs_no_otp(self):
        phone='01000000124'
        status,result=self.post('register',{'name':'عميل بدون رمز','phone':phone,'password':'simple-password-123','confirm_password':'simple-password-123','recovery_answer':'خالد والبحر'})
        self.assertEqual(status,200,result)
        with server.connect() as db:
            account=db.execute('SELECT recovery_salt,recovery_hash FROM users WHERE phone=?',(phone,)).fetchone()
            self.assertTrue(account['recovery_salt']);self.assertNotEqual(account['recovery_hash'],'خالد والبحر')
        self.assertEqual(self.post('login',{'phone':phone,'password':'simple-password-123'})[0],200)

    def test_customer_registration_rejects_ten_digit_phone_without_otp(self):
        phone='0100000124'
        status,result=self.post('register',{'name':'رقم قصير','phone':phone,'password':'simple-password-123','confirm_password':'simple-password-123','recovery_answer':'خالد والبحر'})
        self.assertEqual(status,400,result)
        self.assertIn('11 رقمًا',result['error'])
        with server.connect() as db:
            self.assertIsNone(db.execute('SELECT id FROM users WHERE phone=?',(phone,)).fetchone())

    def test_recovery_answer_resets_password_and_revokes_sessions(self):
        phone='01000000126'
        status,_=self.post('register',{'name':'عميل استرداد','phone':phone,'password':'recovery-old-pass','confirm_password':'recovery-old-pass','recovery_answer':'خالتي سعاد'})
        self.assertEqual(status,200)
        token=self.post('login',{'phone':phone,'password':'recovery-old-pass'})[1]['token']
        bad=self.post('auth/recover',{'phone':phone,'recovery_answer':'إجابة غلط','password':'recovery-new-pass','confirm_password':'recovery-new-pass'})
        self.assertEqual(bad[0],400)
        recovered=self.post('auth/recover',{'phone':'+20 1000000126','recovery_answer':'  خالتي   سعاد ','password':'recovery-new-pass','confirm_password':'recovery-new-pass'})
        self.assertEqual(recovered[0],200,recovered[1])
        self.assertEqual(self.post('logout',{},token)[0],401)
        self.assertEqual(self.post('login',{'phone':phone,'password':'recovery-old-pass'})[0],401)
        self.assertEqual(self.post('login',{'phone':phone,'password':'recovery-new-pass'})[0],200)

    def test_recovery_rejects_short_phone_with_clear_error(self):
        phone='01000000128'
        status,_=self.post('register',{'name':'عميل رقم هاتف','phone':phone,'password':'short-phone-pass','confirm_password':'short-phone-pass','recovery_answer':'إجابة سرية'})
        self.assertEqual(status,200)
        failed=self.post('auth/recover',{'phone':'0115114402','recovery_answer':'إجابة سرية','password':'recovery-new-pass','confirm_password':'recovery-new-pass'})
        self.assertEqual(failed[0],400)
        self.assertIn('11 رقمًا',failed[1]['error'])

    def test_signed_in_customer_can_save_recovery_answer(self):
        phone='01000000127'
        status,_=self.post('register',{'name':'عميل يضيف إجابة','phone':phone,'password':'account-old-pass','confirm_password':'account-old-pass','recovery_answer':'إجابتي الأولى'})
        self.assertEqual(status,200)
        token=self.post('login',{'phone':phone,'password':'account-old-pass'})[1]['token']
        self.assertEqual(self.post('account/recovery-answer',{'current_password':'wrong-password','recovery_answer':'إجابتي الجديدة'},token)[0],403)
        self.assertEqual(self.post('account/recovery-answer',{'current_password':'account-old-pass','recovery_answer':'إجابتي الجديدة'},token)[0],200)

    def test_order_contacts_are_visible_to_customer_and_assigned_driver(self):
        oid=self.wallet_order('assigned')
        with server.connect() as db:
            db.execute("UPDATE orders SET sender_name='المرسل',sender_phone='01000000401',recipient_name='المستلم',recipient_phone='01000000402' WHERE id=?",(oid,))
        customer=next(o for o in self.state_for(self.ct)['orders'] if o['id']==oid)
        dt=self.post('login',{'phone':'01000000003','password':'driver-password-123'})[1]['token']
        driver=next(o for o in self.state_for(dt)['orders'] if o['id']==oid)
        self.assertEqual(customer['driver_phone'],'01000000003')
        self.assertEqual(driver['phone'],'01000000001')
        self.assertEqual(driver['sender_phone'],'01000000401')
        self.assertEqual(driver['recipient_phone'],'01000000402')

    def test_sms_unconfigured_does_not_create_challenge(self):
        with patch.object(features,'sms_ready',return_value=False):
            self.assertEqual(self.post('auth/send-code',{'phone':'01000000123','purpose':'register'})[0],400)
        self.assertEqual(features.normalized_mobile('٠١٠٠٠٠٠٠١٢٣'),'01000000123')

    @classmethod
    def state_for(cls, token):
        with urlopen(Request(cls.base+'/api/state',headers={'Authorization':'Bearer '+token})) as response: return json.load(response)

    def test_app_login_role_separation(self):
        accounts=[('01000000001','customer-password-123','customer'),('01000000003','driver-password-123','driver'),('01000000000','test-owner-password-123','admin')]
        with server.connect() as db:
            before=db.execute('SELECT COUNT(*) FROM sessions').fetchone()[0]
        for phone,password,role in accounts:
            for expected in ('customer','driver','admin'):
                if expected == role: continue
                status,body=self.post('login',{'phone':phone,'password':password,'expected_role':expected})
                self.assertEqual(status,403);self.assertNotIn('token',body)
        with server.connect() as db:
            self.assertEqual(db.execute('SELECT COUNT(*) FROM sessions').fetchone()[0],before)
        for phone,password,role in accounts:
            status,body=self.post('login',{'phone':phone,'password':password,'expected_role':role})
            self.assertEqual(status,200);self.assertEqual(body['role'],role)

    def test_driver_break_maximum_45_minutes(self):
        import time
        token=self.post('login',{'phone':'01000000003','password':'driver-password-123','expected_role':'driver'})[1]['token']
        for minutes in (60,46,-1,True):
            self.assertEqual(self.post('driver/break',{'minutes':minutes},token)[0],400)
        started=int(time.time())
        self.assertEqual(self.post('driver/break',{'minutes':45},token)[0],200)
        until=self.state_for(token)['driver_profile']['break_until']
        self.assertGreaterEqual(until,started+2700);self.assertLessEqual(until,int(time.time())+2700)
        self.assertEqual(self.post('driver/break',{'minutes':0},token)[0],200)
        self.assertEqual(self.post('driver/break',{'minutes':45},self.ct)[0],403)

    def test_owner_sets_driver_email_and_role_restricted_login(self):
        with server.connect() as db:
            profile=dict(db.execute('SELECT d.*,u.username,u.email FROM drivers d JOIN users u ON u.id=d.user_id WHERE d.id=?',(self.did,)).fetchone())
        data={'id':self.did,'name':profile['name'],'phone':profile['phone'],'username':profile['username'],'area':profile['area'],'email':'courier-test@example.test'}
        try:
            self.assertEqual(self.post('driver/update',data,self.ct)[0],403)
            self.assertEqual(self.post('driver/update',data,self.at)[0],200)
            status,body=self.post('login',{'phone':'COURIER-TEST@EXAMPLE.TEST','password':'driver-password-123','expected_role':'driver'})
            self.assertEqual(status,200);self.assertEqual(body['role'],'driver')
            self.assertEqual(self.post('login',{'phone':data['email'],'password':'driver-password-123','expected_role':'customer'})[0],403)
            self.assertEqual(self.post('auth/link-email',{},body['token'])[0],403)
            self.assertEqual(self.post('auth/send-code',{'email':'other@example.test','purpose':'link'},body['token'])[0],403)
        finally:
            data['email']=profile['email'] or ''
            self.post('driver/update',data,self.at)

    def test_driver_shift_selfie_and_owner_only_photo(self):
        token=self.post('login',{'phone':'01000000003','password':'driver-password-123','expected_role':'driver'})[1]['token']
        photo='data:image/png;base64,'+base64.b64encode(b'\x89PNG\r\n\x1a\n'+b'x'*60).decode()
        self.assertEqual(self.post('driver/shift/start',{'selfie':photo},self.ct)[0],403)
        self.assertEqual(self.post('driver/shift/start',{},token)[0],400)
        status,body=self.post('driver/shift/start',{'selfie':photo},token)
        self.assertEqual(status,200);sid=body['shift_id']
        self.assertEqual(self.post('driver/shift/start',{'selfie':photo},token)[1]['shift_id'],sid)
        driver=self.state_for(token);self.assertEqual(driver['driver_shift']['id'],sid);self.assertNotIn('selfie',driver['driver_shift']);self.assertEqual(driver['driver_shifts'],[])
        self.assertTrue(any(x['id']==sid for x in self.state_for(self.at)['driver_shifts']))
        for forbidden in (self.ct,token):
            self.assertEqual(self.post('admin/shift/photo',{'id':sid},forbidden)[0],403)
        self.assertEqual(self.post('admin/shift/photo',{'id':sid},self.at)[1]['photo'],photo)
        self.assertEqual(self.post('driver/shift/end',{},token)[0],200)
        self.assertIsNone(self.state_for(token)['driver_shift'])
        with server.connect() as db:
            self.assertIsNotNone(db.execute('SELECT ended_at FROM driver_shifts WHERE id=?',(sid,)).fetchone()['ended_at'])
            db.execute('UPDATE drivers SET available=1 WHERE id=?',(self.did,))

    def test_daily_shift_expiry_requires_new_selfie(self):
        from datetime import datetime,timezone,timedelta
        photo='data:image/png;base64,'+base64.b64encode(b'\x89PNG\r\n\x1a\n'+b'x'*60).decode()
        token=self.post('login',{'phone':'01000000003','password':'driver-password-123','expected_role':'driver'})[1]['token']
        with server.connect() as db:
            db.execute('UPDATE driver_shifts SET ended_at=? WHERE driver_id=? AND ended_at IS NULL',(server.now(),self.did))
            old=db.execute('INSERT INTO driver_shifts(driver_id,selfie,started_at) VALUES (?,?,?)',(self.did,photo,(datetime.now(timezone.utc)-timedelta(hours=25)).isoformat())).lastrowid
        self.assertTrue(self.state_for(token)['shift_required'])
        self.assertEqual(self.post('driver/shift/start',{},token)[0],400)
        status,body=self.post('driver/shift/start',{'selfie':photo},token)
        self.assertEqual(status,200);self.assertNotEqual(body['shift_id'],old)
        self.assertFalse(self.state_for(token)['shift_required'])
        with server.connect() as db:
            self.assertIsNotNone(db.execute('SELECT ended_at FROM driver_shifts WHERE id=?',(old,)).fetchone()['ended_at'])
        self.assertEqual(self.post('driver/shift/end',{},token)[0],200)
        self.assertTrue(self.state_for(token)['shift_required'])
        with server.connect() as db: db.execute('UPDATE drivers SET available=1 WHERE id=?',(self.did,))

    def test_owner_can_update_payment_and_contact_settings(self):
        original=self.state_for(self.at)['settings']
        data={'wallet':'01000000123','instapay':'payments@example','whatsapp':'01000000124','delivery_fee':original['delivery_fee']}
        try:
            self.assertEqual(self.post('settings',data,self.ct)[0],403)
            self.assertEqual(self.post('settings',data,self.at)[0],200)
            settings=self.state_for(self.ct)['settings']
            self.assertEqual(settings['wallet'],data['wallet']);self.assertEqual(settings['instapay'],data['instapay']);self.assertEqual(settings['whatsapp'],data['whatsapp'])
            data['wallet']='';data['instapay']='01000000125'
            self.assertEqual(self.post('settings',data,self.at)[0],200)
            self.assertEqual(self.state_for(self.ct)['settings']['wallet'],'')
        finally:
            self.post('settings',{k:original.get(k,'') for k in ('wallet','instapay','whatsapp','delivery_fee')},self.at)

    def wallet_order(self, status='delivered'):
        with server.connect() as db:
            return db.execute("INSERT INTO orders(user_id,kind,customer,phone,area,address,payment,payment_status,status,total,delivery_fee,driver_id,created_at,driver_earning_cents,commission_percent,commission_cents,commission_locked,cash_collected) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",(self.customer,'delivery','اختبار محفظة','01000000001',server.AREAS[0],'عنوان','cash','confirmed',status,100,100,self.did,server.now(),9000,10,1000,1,1)).lastrowid

    def test_wallet_reauthentication_settlement_and_redaction(self):
        self.dt=self.post('login',{'phone':'01000000003','password':'driver-password-123'})[1]['token']
        oid=self.wallet_order()
        owner=self.state_for(self.at)
        self.assertFalse(owner['wallet_unlocked']);self.assertEqual(owner['driver_wallets'],{})
        for tok in (self.ct,self.dt):
            self.assertEqual(self.post('admin/wallet/unlock',{'wallet_password':'test-owner-password-123'},tok)[0],403)
        self.assertEqual(self.post('admin/wallet/unlock',{'wallet_password':'wrong'},self.at)[0],400)
        self.assertEqual(self.post('admin/wallet/unlock',{'wallet_password':'test-owner-password-123'},self.at)[0],200)
        driver=self.state_for(self.dt)
        self.assertNotIn('commission_due',driver['driver_wallet']);self.assertNotIn('audit',driver['driver_wallet'])
        order=next(o for o in driver['orders'] if o['id']==oid)
        self.assertFalse(any(k.startswith('commission_') for k in order))
        self.assertEqual(order['driver_earning_cents'],9000)
        before=self.state_for(self.at)['driver_wallets'][str(self.did)]['balance']
        change={'driver_id':self.did,'action':'adjust','amount':'25','reason':'تعديل موثق','wallet_password':'wrong','request_id':'wallet-adjust-test-001'}
        self.assertEqual(self.post('admin/wallet/change',change,self.at)[0],400)
        self.assertEqual(self.state_for(self.at)['driver_wallets'][str(self.did)]['balance'],before)
        change['wallet_password']='test-owner-password-123'
        self.assertEqual(self.post('admin/wallet/change',change,self.at)[0],200)
        self.assertEqual(self.post('admin/wallet/change',change,self.at)[0],200)
        wallet=self.state_for(self.at)['driver_wallets'][str(self.did)]
        self.assertEqual(wallet['balance'],before+25);self.assertEqual(len(wallet['adjustments']),1)
        change.update(action='settle',reason='تم استلام وصرف الفلوس',request_id='wallet-settle-test-001')
        self.assertEqual(self.post('admin/wallet/change',change,self.at)[0],200)
        wallet=self.state_for(self.at)['driver_wallets'][str(self.did)]
        self.assertEqual(wallet['balance'],0);self.assertEqual(wallet['cash_due'],0);self.assertEqual(wallet['commission_due'],0)
        self.assertTrue(wallet['entries']);self.assertEqual(len(wallet['audit']),2)
        self.assertEqual(self.post('admin/wallet/lock',{},self.at)[0],200)
        self.assertEqual(self.post('admin/wallet/change',dict(change,request_id='wallet-locked-test-001'),self.at)[0],400)
        with server.connect() as db: self.assertIsNotNone(db.execute('SELECT id FROM orders WHERE id=?',(oid,)).fetchone())
        self.assertEqual(self.post('driver/earning',{'id':oid,'paid':True,'wallet_password':'test-owner-password-123'},self.at)[0],400)
        self.assertEqual(self.post('admin/wallet/unlock',{'wallet_password':'test-owner-password-123'},self.at)[0],200)
        with server.connect() as db: db.execute('UPDATE wallet_unlocks SET expires=0')
        self.assertFalse(self.state_for(self.at)['wallet_unlocked'])
        self.assertEqual(self.state_for(self.at)['driver_wallets'],{})

    def test_archived_chat_remains_for_admin_and_completed_order_hidden_from_customer(self):
        oid=self.wallet_order('assigned')
        self.assertEqual(self.post('order/chat',{'order_id':oid,'mode':'send','body':'محادثة محفوظة','request_id':'chat-archive-test-001'},self.ct)[0],200)
        with server.connect() as db: db.execute("UPDATE orders SET status='delivered' WHERE id=?",(oid,))
        self.assertFalse(any(o['id']==oid for o in self.state_for(self.ct)['orders']))
        self.assertEqual(self.post('order/chat',{'order_id':oid,'mode':'list'},self.ct)[0],403)
        for tok in (self.ct,self.dt): self.assertEqual(self.post('admin/chat/archive',{'order_id':oid},tok)[0],403)
        status,data=self.post('admin/chat/archive',{'order_id':oid},self.at)
        self.assertEqual(status,200);self.assertEqual(data['messages'][0]['body'],'محادثة محفوظة')
        self.assertEqual(data['messages'][0]['sender_role'],'customer')
        self.assertTrue(any(o['id']==oid for o in self.state_for(self.at)['orders']))
        self.assertTrue(any(r['id']==oid for r in self.state_for(self.ct)['pending_ratings']))

    def test_voice_call_signaling_is_private_to_assigned_order_participants(self):
        oid=self.wallet_order('assigned')
        dt=self.post('login',{'phone':'01000000003','password':'driver-password-123','expected_role':'driver'})[1]['token']
        customer_order=next(o for o in self.state_for(self.ct)['orders'] if o['id']==oid)
        driver_order=next(o for o in self.state_for(dt)['orders'] if o['id']==oid)
        self.assertEqual(customer_order['driver_phone'],'01000000003');self.assertEqual(driver_order['phone'],'01000000001')
        offer={'type':'offer','sdp':'v=0\\r\\n'+'x'*200}
        status,started=self.post('order/call',{'mode':'start','order_id':oid,'offer':offer},self.ct)
        self.assertEqual(status,200);self.assertEqual(started['status'],'ringing')
        self.assertEqual(self.post('order/call',{'mode':'start','order_id':oid,'offer':offer},dt)[0],409)
        incoming=self.post('order/call',{'mode':'check','order_id':oid},dt)[1]
        self.assertEqual(incoming['call']['id'],started['call_id']);self.assertEqual(incoming['call']['offer'],offer)
        answer={'type':'answer','sdp':'v=0\\r\\n'+'y'*200}
        self.assertEqual(self.post('order/call',{'mode':'signal','order_id':oid,'call_id':started['call_id'],'kind':'answer','payload':answer},dt)[0],200)
        candidate={'candidate':'candidate:1 1 UDP 1 127.0.0.1 9 typ host','sdpMid':'0','sdpMLineIndex':0}
        self.assertEqual(self.post('order/call',{'mode':'signal','order_id':oid,'call_id':started['call_id'],'kind':'candidate','payload':candidate},dt)[0],200)
        received=self.post('order/call',{'mode':'check','order_id':oid},self.ct)[1]
        self.assertEqual(received['call']['status'],'connected')
        self.assertEqual([s['kind'] for s in received['signals']],['answer','candidate'])
        self.assertEqual(received['signals'][0]['payload'],answer)
        self.assertEqual(self.post('order/call',{'mode':'check','order_id':oid},self.ot)[0],403)
        self.assertEqual(self.post('order/call',{'mode':'check','order_id':oid},self.at)[0],403)
        self.assertEqual(self.post('order/call',{'mode':'end','order_id':oid,'call_id':started['call_id']},self.ct)[0],200)
        self.assertIsNone(self.post('order/call',{'mode':'check','order_id':oid},dt)[1]['call'])
        with server.connect() as db: db.execute("UPDATE orders SET status='delivered' WHERE id=?",(oid,))
        self.assertEqual(self.post('order/call',{'mode':'check','order_id':oid},self.ct)[0],403)

    def test_voice_call_turn_credentials_are_short_lived_and_relay_only(self):
        with patch.dict(os.environ,{'WALLAHA_TURN_URL':'turn:turn.example.test:3478','WALLAHA_TURN_SECRET':'private-test-secret'}):
            servers,policy=server.order_call_ice_config(42)
        self.assertEqual(policy,'relay');self.assertEqual(servers[1]['urls'],['turn:turn.example.test:3478'])
        self.assertTrue(servers[1]['username'].endswith(':42'));self.assertTrue(servers[1]['credential'])

    def test_registration_without_otp(self):
        code,result=self.post('register',{'name':'جديد','phone':'01000000125','password':'new-password-123','confirm_password':'new-password-123','recovery_answer':'إجابة سرية'})
        self.assertEqual(code,200,result)

    def test_otp_registration_single_use_and_password_reset(self):
        sent={}
        with patch.object(features,'mail_ready',return_value=True),patch.object(features,'send_code',side_effect=lambda email,code:sent.update({email:code})):
            code,r=self.post('auth/send-code',{'email':'new@example.test','purpose':'register'});self.assertEqual(code,200)
            data={'name':'جديد','phone':'01000000004','email':'new@example.test','password':'new-password-123','confirm_password':'new-password-123','challenge_id':r['challenge_id'],'code':sent['new@example.test']}
            self.assertEqual(self.post('register',data)[0],200)
            self.assertEqual(self.post('register',data)[0],400)
            with server.connect() as db:db.execute("DELETE FROM feature_limits WHERE scope='otp-email'")
            code,r=self.post('auth/send-code',{'email':'new@example.test','purpose':'reset'});self.assertEqual(code,200)
            reset={'challenge_id':r['challenge_id'],'code':sent['new@example.test'],'password':'replacement-pass-123','confirm_password':'replacement-pass-123'}
            self.assertEqual(self.post('auth/reset-password',reset)[0],200)
            self.assertEqual(self.post('login',{'phone':'new@example.test','password':'new-password-123'})[0],401)
            self.assertEqual(self.post('login',{'phone':'new@example.test','password':'replacement-pass-123'})[0],200)
            self.assertEqual(self.post('auth/reset-password',reset)[0],400)

    def test_email_verified_registration_still_requires_eleven_digit_mobile(self):
        sent={}
        with patch.object(features,'mail_ready',return_value=True),patch.object(features,'send_code',side_effect=lambda email,code:sent.update({email:code})):
            _,challenge=self.post('auth/send-code',{'email':'short-phone@example.test','purpose':'register'})
        data={'name':'رقم قصير','phone':'0100000124','email':'short-phone@example.test','password':'new-password-123','confirm_password':'new-password-123','challenge_id':challenge['challenge_id'],'code':sent['short-phone@example.test']}
        status,result=self.post('register',data)
        self.assertEqual(status,400,result)
        self.assertIn('11 رقمًا',result['error'])

    def test_code_attempts_survive_failed_requests(self):
        with patch.object(features,'mail_ready',return_value=True),patch.object(features,'send_code'):
            _,r=self.post('auth/send-code',{'email':'attempts@example.test','purpose':'register'})
        for _ in range(6):
            self.assertEqual(self.post('register',{'email':'attempts@example.test','password':'password-123456','confirm_password':'password-123456','challenge_id':r['challenge_id'],'code':'bad'})[0],400)
        with server.connect() as db:self.assertEqual(db.execute('SELECT attempts FROM account_codes WHERE id=?',(r['challenge_id'],)).fetchone()['attempts'],5)

    def test_medicine_without_product_flag_requires_prescription(self):
        data={'client_request_id':'medicine-test','kind':'products','area':server.AREAS[0],'payment':'cash','address':'عنوان العميل','latitude':29.85,'longitude':31.27,'merchant_id':self.mid,'items':[{'product_id':self.pid,'quantity':1}]}
        code,result=self.post('order',data,self.ct);self.assertEqual(code,400);self.assertIn('الوصفة',result['error'])
        data['prescription']='data:image/png;base64,'+base64.b64encode(b'\x89PNG\r\n\x1a\n'+b'x'*60).decode()
        code,result=self.post('order',data,self.ct);self.assertEqual(code,200,result)
        with server.connect() as db:self.assertEqual(db.execute('SELECT status FROM orders WHERE id=?',(result['id'],)).fetchone()['status'],'medicine_review')

    def test_prescription_only_requires_review_quote_and_consent(self):
        data={'client_request_id':'rx-only-test','kind':'products','prescription_only':True,'area':server.AREAS[0],'payment':'cash','address':'عنوان العميل','latitude':29.85,'longitude':31.27,'merchant_id':self.mid,'items':[]}
        self.assertEqual(self.post('order',data,self.ct)[0],400)
        data['prescription']='data:image/png;base64,'+base64.b64encode(b'\x89PNG\r\n\x1a\n'+b'x'*60).decode()
        code,result=self.post('order',data,self.ct);self.assertEqual(code,200,result)
        oid=result['id']
        self.assertEqual(self.post('order/action',{'id':oid,'action':'price','amount':'140','delivery_amount':'40'},self.at)[0],400)
        self.assertEqual(self.post('order/action',{'id':oid,'action':'approve_medicine'},self.at)[0],200)
        with server.connect() as db:
            self.assertEqual(db.execute('SELECT status FROM orders WHERE id=?',(oid,)).fetchone()['status'],'awaiting_quote')
        self.assertEqual(self.post('order/action',{'id':oid,'action':'price','amount':'140','delivery_amount':'150'},self.at)[0],400)
        self.assertEqual(self.post('order/action',{'id':oid,'action':'price','amount':'140','delivery_amount':'40'},self.at)[0],200)
        self.assertEqual(self.post('order/action',{'id':oid,'action':'accept_quote'},self.ot)[0],403)
        self.assertEqual(self.post('order/action',{'id':oid,'action':'accept_quote'},self.ct)[0],200)
        with server.connect() as db:
            order=db.execute('SELECT * FROM orders WHERE id=?',(oid,)).fetchone()
            self.assertEqual(order['total'],140);self.assertEqual(order['delivery_fee'],40)
            self.assertEqual(order['quote_accepted'],1)
            db.execute("UPDATE orders SET driver_id=?,status='assigned' WHERE id=?",(self.did,oid))
        dt=self.post('login',{'phone':'01000000003','password':'driver-password-123'})[1]['token']
        driver_order=next(o for o in self.state_for(dt)['orders'] if o['id']==oid)
        self.assertEqual(driver_order['prescription'],data['prescription'])
        self.assertNotIn('prescription',next(o for o in self.state_for(self.ct)['orders'] if o['id']==oid))

    def test_driver_permissions_edit_delete_restore(self):
        self.assertEqual(self.post('driver/update',{'id':self.did},self.ct)[0],403)
        data={'id':self.did,'name':'اسم جديد','phone':'01000000003','username':'اسم_جديد','area':server.AREAS[0]}
        self.assertEqual(self.post('driver/update',data,self.at)[0],200)
        self.assertEqual(self.post('driver/delete',{'id':self.did},self.at)[0],200)
        self.assertEqual(self.post('login',{'phone':'اسم_جديد','password':'driver-password-123'})[0],401)
        with server.connect() as db:
            self.assertIsNotNone(db.execute('SELECT * FROM drivers WHERE id=?',(self.did,)).fetchone())
            self.assertEqual(db.execute('SELECT count(*) FROM sessions WHERE user_id=?',(self.driver,)).fetchone()[0],0)
        self.assertEqual(self.post('driver/availability',{'id':self.did,'available':True},self.at)[0],400)
        self.assertEqual(self.post('driver/restore',{'id':self.did},self.at)[0],200)
        self.assertEqual(self.post('login',{'phone':'اسم_جديد','password':'driver-password-123'})[0],200)

    def test_driver_with_open_order_cannot_be_deleted(self):
        with server.connect() as db:
            oid=db.execute("INSERT INTO orders(user_id,kind,customer,phone,area,address,payment,payment_status,status,driver_id,created_at) VALUES (?,?,?,?,?,?,?,?,?,?,?)",(self.customer,'delivery','عميل','01000000001',server.AREAS[0],'عنوان','cash','confirmed','assigned',self.did,server.now())).lastrowid
        try:
            self.assertEqual(self.post('driver/delete',{'id':self.did},self.at)[0],400)
        finally:
            with server.connect() as db:db.execute("UPDATE orders SET status='cancelled' WHERE id=?",(oid,))

    def test_otp_expiry_is_enforced(self):
        with patch.object(features,'mail_ready',return_value=True),patch.object(features,'send_code'):
            _,r=self.post('auth/send-code',{'email':'expired@example.test','purpose':'register'})
        with server.connect() as db:db.execute('UPDATE account_codes SET expires=0 WHERE id=?',(r['challenge_id'],))
        self.assertEqual(self.post('register',{'email':'expired@example.test','password':'password-123456','confirm_password':'password-123456','challenge_id':r['challenge_id'],'code':'123456'})[0],400)

    def test_driver_password_confirmation(self):
        self.assertEqual(self.post('driver',{'name':'طيار جديد','phone':'01000000009','username':'طيار_جديد','password':'new-driver-password','confirm_password':'wrong','area':server.AREAS[0]},self.at)[0],400)

    def test_ratings_only_participants_of_delivered_order(self):
        with server.connect() as db:
            oid=db.execute("INSERT INTO orders(user_id,kind,customer,phone,area,address,payment,payment_status,status,driver_id,created_at) VALUES (?,?,?,?,?,?,?,?,?,?,?)",(self.customer,'delivery','عميل','01000000001',server.AREAS[0],'عنوان','cash','confirmed','delivered',self.did,server.now())).lastrowid
        self.assertEqual(self.post('rating',{'order_id':oid,'stars':5},self.ot)[0],403)
        self.assertEqual(self.post('rating',{'order_id':oid,'stars':6},self.ct)[0],400)
        self.assertEqual(self.post('rating',{'order_id':oid,'stars':5},self.ct)[0],200)
        self.assertEqual(self.post('rating',{'order_id':oid,'stars':4},self.ct)[0],200)
        with server.connect() as db:self.assertEqual(db.execute('SELECT count(*) FROM ratings WHERE order_id=?',(oid,)).fetchone()[0],1)

    def test_support_and_admin_reply(self):
        code,r=self.post('support',{'message':'محتاج مساعدة','use_ai':False},self.ct);self.assertEqual(code,200);self.assertFalse(r['ai'])
        self.assertEqual(self.post('support/reply',{'id':r['id'],'answer':'تم الرد'},self.ot)[0],403)
        self.assertEqual(self.post('support/reply',{'id':r['id'],'answer':'تم الرد'},self.at)[0],200)
        with server.connect() as db:
            user=db.execute('SELECT * FROM users WHERE id=?',(self.other,)).fetchone()
            self.assertEqual(features.feature_state(db,user)['support_tickets'],[])

    def test_existing_account_can_link_email(self):
        sent={}
        with patch.object(features,'mail_ready',return_value=True),patch.object(features,'send_code',side_effect=lambda email,code:sent.update({email:code})):
            code,r=self.post('auth/send-code',{'email':'existing@example.test','purpose':'link'},self.ct);self.assertEqual(code,200)
            data={'challenge_id':r['challenge_id'],'code':sent['existing@example.test'],'current_password':'customer-password-123'}
            self.assertEqual(self.post('auth/link-email',data,self.ot)[0],400)
            self.assertEqual(self.post('auth/link-email',data,self.ct)[0],200)
            with server.connect() as db:self.assertEqual(db.execute('SELECT email FROM users WHERE id=?',(self.customer,)).fetchone()['email'],'existing@example.test')

class SMSDeliveryTests(unittest.TestCase):
    def test_sms_provider_request_and_failure(self):
        from urllib.parse import parse_qs
        env={'TWILIO_ACCOUNT_SID':'AC'+'a'*32,'TWILIO_AUTH_TOKEN':'server-secret','TWILIO_MESSAGING_SERVICE_SID':'MG'+'b'*32}
        with patch.dict(os.environ,env,clear=True), patch.object(features,'urlopen') as send:
            send.return_value.__enter__.return_value=io.BytesIO(b'{"sid":"SMtest","status":"queued"}')
            features.send_sms_code('01000000124','123456')
            body=parse_qs(send.call_args.args[0].data.decode())
            self.assertEqual(body['To'],['+201000000124'])
            self.assertIn('123456',body['Body'][0])
            send.side_effect=OSError('server-secret')
            with self.assertRaises(ValueError) as failure: features.send_sms_code('01000000124','123456')
            self.assertNotIn('server-secret',str(failure.exception))


class EmailDeliveryTests(unittest.TestCase):
    def test_resend_requires_key_and_sender(self):
        with patch.dict(os.environ,{'RESEND_API_KEY':'test-key'},clear=True):
            self.assertFalse(features.mail_ready())
            with self.assertRaises(ValueError):features.send_code('client@example.test','123456')
        with patch.dict(os.environ,{'RESEND_API_KEY':'test-key','WALLAHA_EMAIL_FROM':'otp@verified.example.test'},clear=True):
            self.assertTrue(features.mail_ready())

    def test_resend_sends_only_code_to_requested_recipient(self):
        with patch.dict(os.environ,{'RESEND_API_KEY':'test-key','WALLAHA_EMAIL_FROM':'otp@verified.example.test'},clear=True),patch.object(features,'urlopen',return_value=io.StringIO('{"id":"email-test"}')) as request:
            features.send_code('client@example.test','123456')
            req=request.call_args.args[0]
            self.assertEqual(req.full_url,'https://api.resend.com/emails')
            payload=json.loads(req.data)
            self.assertEqual(payload['to'],['client@example.test'])
            self.assertIn('123456',payload['text'])
            self.assertEqual(set(payload),{'from','to','subject','text'})

    def test_resend_failure_does_not_report_success_or_leak_secret(self):
        with patch.dict(os.environ,{'RESEND_API_KEY':'test-key','WALLAHA_EMAIL_FROM':'otp@verified.example.test'},clear=True):
            for response in ('{}','not-json'):
                with patch.object(features,'urlopen',return_value=io.StringIO(response)),self.assertRaises(ValueError) as error:
                    features.send_code('client@example.test','123456')
                self.assertNotIn('test-key',str(error.exception))
                self.assertNotIn('123456',str(error.exception))
            with patch.object(features,'urlopen',side_effect=OSError('test-key')),self.assertRaises(ValueError) as error:
                features.send_code('client@example.test','123456')
            self.assertNotIn('test-key',str(error.exception))

if __name__=='__main__':unittest.main()
