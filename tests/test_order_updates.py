import hashlib
import json
import unittest
from unittest.mock import Mock
import server
import chat_notifications as push
import test_store_handoff as fixtures


class OrderUpdateTests(unittest.TestCase):
    def setUp(self):
        self.shop=fixtures.StoreHandoffTest()
        self.shop.setUp()
        self.addCleanup(self.shop.doCleanups)
        self.app=self.shop.app
        self.owner=self.shop.store_user
        with server.connect() as db:
            db.execute("UPDATE merchants SET category='صيدلية' WHERE id=?",(self.shop.store,))
            db.execute("INSERT OR IGNORE INTO categories(name,active) VALUES('صيدلية',1)")
            db.execute("UPDATE categories SET active=1,deleted=0 WHERE name='صيدلية'")
            db.execute("INSERT OR IGNORE INTO chat_push_key VALUES(1,'test','test')")
            for uid,role in [(self.app.customer,'customer'), (self.owner,'merchant'), (self.shop.other_user,'merchant')]:
                endpoint='android:fake' if role=='customer' else 'web'+str(uid)
                db.execute('INSERT INTO chat_push_devices(endpoint,role,user_id,session_hash,subscription) VALUES(?,?,?,?,?)',
                    (endpoint,role,uid,hashlib.sha256(str(uid).encode()).hexdigest(),json.dumps(dict(registration=str(uid)))))
        self.web=Mock()
        self.native=Mock(return_value=True)

    def start(self,payment='cash'):
        data=dict(client_request_id='rx-001',kind='products',area=list(server.AREAS)[0],payment=payment,
            address='test',latitude=29.85,longitude=31.27,merchant_id=self.shop.store,
            prescription_only=True,prescription='data:image/jpeg;base64,/9j/')
        oid=self.app.post(self.app.customer,'/api/order',data)['id']
        self.assertEqual(self.app.post(self.app.customer,'/api/order',data)['id'],oid)
        return oid

    def poll(self,oid):
        result=self.app.request(self.owner,'/api/store/order-alerts')[1]
        return [a for a in result['orders'] if a['order_id']==oid]

    def flush(self):
        self.assertTrue(push.deliver_update(server.connect,self.web,self.native))
        self.assertFalse(push.deliver_update(server.connect,self.web,self.native))

    def test_chain(self):
        oid=self.start()
        initial=self.poll(oid)[0]['id']
        self.flush()
        self.assertEqual(self.web.call_args.kwargs['subscription_info']['registration'],str(self.owner))
        self.assertEqual(self.app.request(self.shop.other_user,'/api/store/order-alerts')[1]['orders'],[])
        self.app.post(self.owner,'/api/store/prescription-reply',dict(id=oid,action='quote',products_amount=50,note='private'))
        self.assertEqual(self.poll(oid),[])
        self.flush()
        self.assertEqual(self.native.call_args.args[0],str(self.app.customer))
        self.assertNotIn('private',str(self.native.call_args))
        self.assertNotIn('base64',str(self.native.call_args))
        self.app.post(self.app.customer,'/api/order/action',dict(id=oid,action='accept_quote'))
        self.assertNotEqual(initial,self.poll(oid)[0]['id'])
        self.flush()
        self.assertEqual(self.web.call_count,2)

    def test_decline(self):
        oid=self.start()
        self.app.post(self.owner,'/api/store/prescription-reply',dict(id=oid,action='quote',products_amount=30))
        self.app.post(self.app.customer,'/api/order/action',dict(id=oid,action='decline_quote'))
        self.assertIn('رفض',self.poll(oid)[0]['detail'])
        while push.deliver_update(server.connect,self.web,self.native):pass
        self.native.assert_not_called()
        self.web.assert_called_once()

    def test_unavailable_and_logout(self):
        oid=self.start()
        self.flush()
        self.app.post(self.owner,'/api/store/prescription-reply',dict(id=oid,action='unavailable',note='private'))
        with server.connect() as db:
            self.assertEqual(db.execute('select kind from rx_push_queue').fetchone()[0],'unavailable')
            db.execute('delete from sessions where user_id=?',(self.app.customer,))
        self.assertFalse(push.deliver_update(server.connect,self.web,self.native))
        self.native.assert_not_called()

    def test_returns(self):
        for stage in ('returning','returned'):
            with server.connect() as db:
                db.execute('UPDATE orders SET status=? WHERE id=?',(stage,self.app.oid))
                push.order_update(db,self.app.oid,stage)
            result=self.app.request(self.owner,'/api/store/orders?view=history&include_returns=1')[1]
            self.assertEqual([x['status'] for x in result['orders']],[stage])
            self.flush()

    def test_wallet_is_not_ready_until_payment(self):
        oid=self.start('wallet')
        self.app.post(self.owner,'/api/store/prescription-reply',dict(id=oid,action='quote',products_amount=30))
        self.app.post(self.app.customer,'/api/order/action',dict(id=oid,action='accept_quote'))
        pending=self.poll(oid)[0]
        self.assertIn('انتظر',pending['detail'])
        self.app.post(self.app.customer,'/api/order/action',dict(id=oid,action='submit_proof',proof='data:image/jpeg;base64,/9j/'))
        self.app.post(self.app.owner,'/api/order/action',dict(id=oid,action='confirm_payment'))
        self.assertEqual(self.poll(oid)[0]['id'],oid)
        self.assertNotEqual(pending['id'],oid)

    def test_browser_store_opt_in_and_out(self):
        body=dict(subscription=dict(endpoint='https://fcm.googleapis.com/fcm/send/test',
            keys=dict(auth=push.b64url(bytes(16)),p256dh=push.b64url(bytes([4])+bytes(64)))),enabled=True)
        self.assertEqual(self.app.request(self.app.customer,'/api/store/subscribe',body)[0],403)
        self.assertTrue(self.app.post(self.owner,'/api/store/subscribe',body)['enabled'])
        oid=self.start()
        self.assertFalse(self.app.post(self.owner,'/api/store/subscribe',dict(body,enabled=False))['enabled'])
        while push.deliver_update(server.connect,self.web,self.native):pass
        self.web.assert_called_once()
        self.app.post(self.app.customer,'/api/order/action',dict(id=oid,action='customer_cancel'))
        self.assertIn('ألغى',self.poll(oid)[0]['detail'])

    def test_retries_then_discards_expired_update(self):
        self.start()
        self.web.side_effect=TimeoutError()
        self.assertTrue(push.deliver_update(server.connect,self.web,self.native))
        with server.connect() as db:
            self.assertEqual(db.execute('SELECT attempts FROM rx_push_queue').fetchone()[0],1)
            db.execute('UPDATE rx_push_queue SET retry_at=0,expires=0')
        self.flush()
        self.web.assert_called_once()
