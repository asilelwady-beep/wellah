import hashlib
import os
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

import server


class TripProximityTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        database = patch.object(server, 'DB', Path(temp.name) / 'test.sqlite')
        database.start()
        self.addCleanup(database.stop)
        with patch.dict(os.environ, {'WALLAHA_ADMIN_PASSWORD': 'proximity-test-only'}):
            server.init()
        with server.connect() as db:
            self.owner = db.execute("SELECT id FROM users WHERE role='admin'").fetchone()[0]
            self.driver = server.create_user(db, 'Test Driver', '01000000001', 'driver', 'proximity-test-only')
            self.customer = server.create_user(db, 'Test Customer', '01000000002', 'customer', 'proximity-test-only')
            self.did = db.execute("INSERT INTO drivers(user_id,name,area) VALUES(?, 'Test Driver','A')", (self.driver,)).lastrowid
            db.execute("INSERT INTO driver_shifts(driver_id,selfie,started_at) VALUES(?,'test',?)", (self.did,server.now()))
            self.oid = db.execute("""INSERT INTO orders(user_id,driver_id,kind,customer,phone,area,address,payment,
                payment_status,status,latitude,longitude,created_at,offer_until) VALUES(?,?,'products','Test','0',
                'A','Test destination','cash','confirmed','offered',30.0,31.0,?,?)""",
                (self.customer,self.did,server.now(),int(time.time())+60)).lastrowid
            for uid in (self.owner, self.driver, self.customer):
                token = hashlib.sha256(str(uid).encode()).hexdigest()
                db.execute('INSERT INTO sessions VALUES(?,?,?)', (token,uid,int(time.time())+3600))

    def request(self, uid, path, data=None):
        handler = object.__new__(server.Handler)
        handler.path = path
        handler.headers = {'Authorization': 'Bearer '+str(uid)}
        handler.client_address = ('127.0.0.1', 0)
        handler.body = lambda: data
        result = []
        handler.respond = lambda value, code=200: result.extend((code,value))
        (handler.do_GET if data is None else handler.do_POST)()
        return result

    def post(self, uid, path, data):
        code, value = self.request(uid,path,data)
        self.assertEqual(code,200,value)
        return value

    def location(self, **changes):
        sample = dict(foreground=True, accuracy_m=8, fix_ms=time.time()*1000,lat=30.0002,lon=31.0)
        self.post(self.driver,'/api/location',{**sample,**changes})

    def alerts(self):
        code, state = self.request(self.owner,'/api/state?admin_catalog=summary')
        self.assertEqual(code,200)
        return state['trip_proximity_alerts']

    def action(self, uid, action):
        self.post(uid,'/api/order/action',{'id':self.oid,'action':action})

    def test_cash_limit_pauses_new_orders_until_owner_records_cash(self):
        password = 'proximity-test-only'
        path = '/api/admin/wallet/change'
        self.post(self.owner, '/api/admin/wallet/unlock', {'wallet_password': password})
        change = {'driver_id': self.did, 'wallet_password': password, 'reason': 'Wallet limit test'}
        with server.connect() as db:
            db.execute("UPDATE drivers SET lat=30,lon=31,location_at=? WHERE id=?",
                       (server.now(), self.did))
            db.execute("UPDATE orders SET pickup_lat=30,pickup_lon=31 WHERE id=?", (self.oid,))
            existing = db.execute("""INSERT INTO orders(driver_id,kind,customer,phone,area,address,
                payment,payment_status,status,total,cash_collected,created_at)
                VALUES(?,'products','Test','0','A','Test','cash','confirmed','delivered',100.20,1,?)""",
                (self.did,server.now())).lastrowid
            active = db.execute("""INSERT INTO orders(driver_id,kind,customer,phone,area,address,
                payment,payment_status,status,total,created_at)
                VALUES(?,'products','Test','0','A','Test','cash','confirmed','on_way',10,?)""",
                (self.did,server.now())).lastrowid

        payload = {**change, 'action': 'cash_limit', 'amount': '100.20', 'request_id': 'cash-limit-1'}
        self.assertEqual(self.request(self.driver, path, payload)[0], 403)
        self.assertEqual(self.request(self.owner, path, {**payload, 'amount': '100.201'})[0], 400)
        wallet = self.post(self.owner, path, payload)['wallet']
        self.assertTrue(wallet['cash_limit_blocked'])
        self.assertEqual(wallet['cash_due'], wallet['cash_limit'])
        self.assertEqual(self.post(self.owner, path, payload)['wallet']['cash_limit'], 100.20)
        self.assertEqual(self.request(self.driver, '/api/driver/offers')[1]['offers'], [])
        self.assertTrue(self.request(self.driver, '/api/state')[1]['driver_wallet']['cash_limit_blocked'])
        self.assertEqual(self.request(self.owner, '/api/order/reassign',
                                      {'id': self.oid, 'driver_id': self.did}),
                         [400, {'error': server.CASH_LIMIT_MESSAGE}])

        # An older client may still try to accept an outstanding offer.
        with server.connect() as db:
            db.execute("UPDATE orders SET driver_id=?,status='offered',offer_until=? WHERE id=?",
                       (self.did,int(time.time())+60,self.oid))
        self.assertEqual(self.request(self.driver, '/api/order/action',
                                      {'id': self.oid, 'action': 'accept_offer'}),
                         [400, {'error': server.CASH_LIMIT_MESSAGE}])
        self.post(self.driver, '/api/order/action', {'id': active, 'action': 'delivered',
                  'cash_collected': True, 'delivery_photo': 'data:image/png;base64,iVBORw0KGgo='})
        self.assertEqual(self.request(self.driver, '/api/driver/offers')[1]['offers'], [])

        self.post(self.owner, '/api/order/action', {'id': existing, 'action': 'settle_cash',
                  'wallet_password': password})
        self.assertEqual([offer['id'] for offer in self.request(self.driver, '/api/driver/offers')[1]['offers']],
                         [self.oid])
        self.assertFalse(self.request(self.driver, '/api/state')[1]['driver_wallet']['cash_limit_blocked'])
        self.action(self.driver, 'accept_offer')
        wallet = self.post(self.owner, path, {**payload, 'amount': '', 'request_id': 'cash-limit-2'})['wallet']
        self.assertIsNone(wallet['cash_limit'])
        self.assertEqual(wallet['cash_due'], 10)

    def test_platform_debt_limit_grace_discount_and_credit(self):
        password='proximity-test-only'
        path='/api/admin/wallet/change'
        self.post(self.owner,'/api/admin/wallet/unlock',{'wallet_password':password})
        change={'driver_id':self.did,'wallet_password':password,'reason':'Debt limit test'}
        with server.connect() as db:
            db.execute("UPDATE drivers SET lat=30,lon=31,location_at=? WHERE id=?",(server.now(),self.did))
            db.execute("UPDATE orders SET pickup_lat=30,pickup_lon=31 WHERE id=?",(self.oid,))
            debt_order=db.execute("""INSERT INTO orders(driver_id,kind,customer,phone,area,address,
                payment,payment_status,status,total,commission_cents,cash_collected,created_at)
                VALUES(?,'products','Test','0','A','Test','cash','confirmed','delivered',2000,20000,1,?)""",
                (self.did,server.now())).lastrowid
        payload={**change,'action':'debt_limit','amount':'200','grace':'100','request_id':'debt-limit-1'}
        self.assertEqual(self.request(self.owner,path,{**payload,'grace':'100.001'})[0],400)
        wallet=self.post(self.owner,path,payload)['wallet']
        self.assertEqual(wallet['debt'],{'balance_cents':-20000,'limit_cents':20000,
                                         'grace_cents':10000,'remaining_cents':10000,'state':'grace'})
        self.assertIsNone(wallet['cash_limit'])
        self.assertEqual([o['id'] for o in self.request(self.driver,'/api/driver/offers')[1]['offers']],[self.oid])
        with server.connect() as db:
            db.execute("UPDATE orders SET commission_cents=30000 WHERE id=?",(debt_order,))
        self.assertEqual(self.request(self.driver,'/api/order/action',{'id':self.oid,'action':'accept_offer'}),
                         [400,{'error':server.DEBT_LIMIT_MESSAGE}])
        payload={**payload,'request_id':'debt-limit-2'}
        self.assertEqual(self.post(self.owner,path,payload)['wallet']['debt']['state'],'blocked')
        self.assertEqual(self.request(self.driver,'/api/driver/offers')[1]['offers'],[])
        self.assertEqual(self.request(self.owner,'/api/order/reassign',{'id':self.oid,'driver_id':self.did}),
                         [400,{'error':server.DEBT_LIMIT_MESSAGE}])
        credit={**change,'action':'credit','amount':'40','request_id':'debt-credit-1'}
        for _ in range(2):
            wallet=self.post(self.owner,path,credit)['wallet']
            self.assertEqual(wallet['debt']['balance_cents'],-26000)
        self.assertEqual(wallet['debt']['state'],'grace')
        self.assertEqual([o['id'] for o in self.request(self.driver,'/api/driver/offers')[1]['offers']],[self.oid])
        self.action(self.driver,'accept_offer')

        with server.connect() as db:
            # A further 270-pound credit covers the 260-pound debt and leaves 10.
            promo=db.execute("""INSERT INTO orders(driver_id,kind,customer,phone,area,address,payment,
                payment_status,status,total,discount_cents,commission_cents,created_at)
                VALUES(?,'products','Test','0','A','Test','wallet','confirmed','delivered',0,27000,-27000,?)""",
                (self.did,server.now())).lastrowid
        wallet=self.request(self.driver,'/api/state')[1]['driver_wallet']
        self.assertEqual(wallet['debt']['balance_cents'],1000)
        self.assertEqual(wallet['debt']['state'],'open')
        self.assertEqual(wallet['cash_due'],2000)
        self.assertEqual(next(o for o in wallet['entries'] if o['id']==promo)['discount_cents'],27000)

    def test_auto_priced_cash_ride_waits_and_dispatches_when_driver_becomes_available(self):
        order = {
            'kind': 'ride', 'vehicle': 'موتوسيكل', 'area': server.AREAS[0],
            'address': 'Test destination', 'latitude': 29.81, 'longitude': 31.25,
            'pickup': 'Test pickup', 'destination': 'Test destination',
            'pickup_lat': 29.85, 'pickup_lon': 31.27,
            'payment': 'cash', 'client_request_id': 'cash-ride-dispatch',
        }
        with server.connect() as db:
            db.execute('DELETE FROM orders WHERE id=?', (self.oid,))
            db.executemany('INSERT OR REPLACE INTO settings(key,value) VALUES (?,?)', [
                ('ride_motorbike_base_km', '3'),
                ('ride_motorbike_base', '30'),
                ('ride_motorbike_extra', '5'),
            ])
        with patch.object(server, 'fetch_road_km', return_value=3):
            quote = self.post(self.customer, '/api/delivery-quote', order)
            order['delivery_quote'] = quote['quote_token']
            created = self.post(self.customer, '/api/order', order)
        self.assertEqual(created['status'], 'awaiting_driver')
        self.assertIsNone(created['driver_id'])

        with server.connect() as db:
            db.execute('UPDATE drivers SET lat=?,lon=?,location_at=? WHERE id=?',
                       (29.85, 31.27, server.now(), self.did))
        offers = self.request(self.driver, '/api/driver/offers')[1]['offers']
        self.assertEqual([offer['id'] for offer in offers], [created['id']])

    def test_notification_tones_are_independent_and_owner_managed(self):
        path = '/api/admin/notification-tones'
        state_path = '/api/state'
        offer_path = '/api/driver/offers'
        self.assertEqual(self.request(self.customer, state_path)[1]['notification_tone'], 'soft')
        self.assertEqual(self.request(self.driver, offer_path)[1]['notification_tone'], 'clear')

        selection = {'customer': 'bell', 'driver': 'soft'}
        self.assertEqual(self.request(self.driver, path, selection)[0], 403)
        self.assertEqual(self.request(self.customer, path, selection)[0], 403)
        self.assertEqual(self.request(self.owner, path, {**selection, 'driver': 'unknown'})[0], 400)
        self.post(self.owner, path, selection)
        self.assertEqual(self.request(self.owner, state_path + '?admin_catalog=summary')[1]['notification_tones'], {**selection, 'merchant': 'soft'})
        self.assertEqual(self.request(self.customer, state_path)[1]['notification_tone'], 'bell')
        self.assertEqual(self.request(self.driver, state_path)[1]['notification_tone'], 'soft')
        self.assertEqual(self.request(self.driver, offer_path)[1]['notification_tone'], 'soft')
        repeats = {'customer': {'count': 2, 'interval_seconds': 3},
                   'driver': {'count': 5, 'interval_seconds': 1},
                   'merchant': {'count': 4, 'interval_seconds': 2}}
        self.assertEqual(self.request(self.owner, path, {**selection, 'repeats': {'merchant': {
            'count': 0, 'interval_seconds': 2
        }}})[0], 400)
        self.assertEqual(self.request(self.owner, path, {**selection, 'repeats': {'driver': {
            'count': True, 'interval_seconds': 2
        }}})[0], 400)
        self.post(self.owner, path, {**selection, 'repeats': repeats})
        self.post(self.owner, path, selection)
        self.assertEqual(self.request(self.owner, state_path + '?admin_catalog=summary')[1]['notification_repeats'], repeats)
        self.assertEqual(self.request(self.customer, '/api/customer-sync?since=0')[1]['notification_repeat'], repeats['customer'])
        self.assertEqual(self.request(self.driver, offer_path)[1]['notification_repeat'], repeats['driver'])
        self.assertEqual(self.request(self.owner, path, {'customer': 'clear'})[0], 400)
        self.assertEqual(self.request(self.customer, state_path)[1]['notification_tone'], 'bell')

    def test_driver_announcements_target_broadcast_and_read_receipts(self):
        with server.connect() as db:
            other = server.create_user(db,'Other Driver','01000000003','driver','proximity-test-only')
            db.execute("INSERT INTO drivers(user_id,name,area) VALUES(?,'Other Driver','A')",(other,))
            db.execute('INSERT INTO sessions VALUES(?,?,?)',
                       (hashlib.sha256(str(other).encode()).hexdigest(),other,int(time.time())+3600))
        post_path='/api/admin/driver-announcements'
        private={'driver_id':self.did,'body':'رسالة خاصة','request_id':'private-send'}
        self.assertEqual(self.request(self.driver,post_path,private)[0],403)
        self.post(self.owner,post_path,private)
        self.post(self.owner,post_path,private)
        self.post(self.owner,post_path,{'driver_id':None,'body':'رسالة للكل','request_id':'broadcast-send'})
        self.assertNotIn('driver_announcements',self.request(self.customer,'/api/state')[1])
        mine=self.request(self.driver,'/api/state')[1]['driver_announcements']
        self.assertEqual([m['body'] for m in mine],['رسالة للكل','رسالة خاصة'])
        self.assertEqual([m['body'] for m in self.request(other,'/api/state')[1]['driver_announcements']],['رسالة للكل'])
        self.post(self.driver,'/api/driver/announcements/read',{'through':mine[0]['id']})
        self.assertTrue(all(m['read_at'] for m in self.request(self.driver,'/api/state')[1]['driver_announcements']))
        self.assertIsNone(self.request(other,'/api/state')[1]['driver_announcements'][0]['read_at'])

    def test_disciplinary_deduction_is_negative_and_audited_once(self):
        password='proximity-test-only'
        change='/api/admin/wallet/change'
        with server.connect() as db:
            db.execute("UPDATE orders SET status='delivered',driver_earning_cents=5000 WHERE id=?",(self.oid,))
        self.post(self.owner,'/api/admin/wallet/unlock',{'wallet_password':password})
        payload={'driver_id':self.did,'wallet_password':password,'action':'discipline',
                 'amount':'20','reason':'سبب تجريبي','request_id':'discipline-test-1'}
        self.assertEqual(self.request(self.driver,change,payload)[0],403)
        self.assertEqual(self.request(self.owner,change,{**payload,'amount':'-20'})[0],400)
        self.assertEqual(self.request(self.owner,change,{**payload,'amount':'55'})[0],400)
        self.post(self.owner,change,payload)
        self.post(self.owner,change,payload)
        with server.connect() as db:
            wallet=server.driver_wallet(db,self.did)
            self.assertEqual(wallet['balance'],30)
            self.assertEqual(len(wallet['adjustments']),1)
            self.assertEqual(wallet['adjustments'][0]['kind'],'discipline')
            self.assertEqual(wallet['audit'][0]['action'],'discipline')
        self.post(self.owner,change,{**payload,'action':'pay','request_id':'discipline-pay-1'})
        wallet=self.request(self.driver,'/api/state')[1]['driver_wallet']
        self.assertEqual(wallet['balance'],0)
        self.assertEqual(wallet['adjustments'][0]['reason'],payload['reason'])
        self.assertEqual(wallet['adjustments'][0]['settled'],1)

    def test_decline_then_reopen_and_review(self):
        self.action(self.driver,'accept_offer')
        self.action(self.driver,'withdraw_order')
        with server.connect() as db:
            order=db.execute('SELECT driver_id,status FROM orders WHERE id=?',(self.oid,)).fetchone()
            self.assertEqual(tuple(order),(None,'awaiting_driver'))
            db.execute('UPDATE cancelled_trip_checks SET since=?',(time.time()-1798,))
        self.location()
        first = self.alerts()
        self.assertEqual(len(first),1)
        alert = first[0]
        self.assertEqual((alert['driver_id'],alert['order_id'],alert['reason']), (self.did,self.oid,'driver_withdrawal'))
        self.assertAlmostEqual(alert['distance_m'],22,delta=1)
        self.location(lat=30.0)
        self.assertEqual(first,self.alerts())
        review = {'order_id':self.oid,'driver_id':self.did}
        for uid in (self.driver,self.customer):
            self.assertNotIn('trip_proximity_alerts',self.request(uid,'/api/state')[1])
            self.assertEqual(self.request(uid,'/api/trip-alert/review',review)[0],403)
        self.post(self.owner,'/api/trip-alert/review',review)
        self.assertEqual(self.alerts()[0]['reviewed'],1)

    def test_nearby_visit_on_another_accepted_order_is_exempt(self):
        self.action(self.driver,'accept_offer')
        self.action(self.driver,'withdraw_order')
        with server.connect() as db:
            other = db.execute(
                "INSERT INTO orders(user_id,driver_id,kind,customer,phone,area,address,payment,payment_status,status,created_at) "
                "VALUES(?,?,'products','Other','0','A','Another destination','cash','confirmed','assigned',?)",
                (self.customer,self.did,server.now()),
            ).lastrowid
        self.location(lat=30.01)
        with server.connect() as db:
            self.assertIsNotNone(db.execute('SELECT 1 FROM cancelled_trip_checks WHERE order_id=?',(self.oid,)).fetchone())
        self.location()
        self.assertEqual(self.alerts(),[])
        with server.connect() as db:
            db.execute("UPDATE orders SET status='delivered' WHERE id=?",(other,))
        self.location()
        self.assertEqual(self.alerts(),[])

    def test_invalid_samples_and_off_shift_are_ignored(self):
        old_fix = time.time()*1000
        self.action(self.customer,'customer_cancel')
        for changes in ({'foreground':False},{'accuracy_m':70},{'fix_ms':old_fix},
                        {'fix_ms':old_fix-120000},{'lat':30.001},{'lat':30.00085,'accuracy_m':15}):
            self.location(**changes)
        self.assertEqual(self.alerts(),[])
        with server.connect() as db:
            db.execute("UPDATE driver_shifts SET ended_at=? WHERE driver_id=?",(server.now(),self.did))
        self.location()
        self.assertEqual(self.alerts(),[])

    def test_owner_cancellation_and_expiry(self):
        self.action(self.owner,'cancel')
        with server.connect() as db:
            db.execute('UPDATE cancelled_trip_checks SET since=?',(time.time()-1801,))
        self.location()
        self.assertEqual(self.alerts(),[])

    def test_declining_unaccepted_offer_does_not_create_alert(self):
        self.action(self.driver,'decline_offer')
        self.location()
        self.assertEqual(self.alerts(),[])

    def test_manual_reassignment_clears_pending_check(self):
        self.action(self.driver,'accept_offer')
        self.action(self.driver,'withdraw_order')
        self.post(self.owner,'/api/order/reassign',{'id':self.oid,'driver_id':self.did})
        self.location()
        self.assertEqual(self.alerts(),[])


if __name__ == '__main__':
    unittest.main()
