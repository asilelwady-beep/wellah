import base64
import gzip
import json
import random
import unittest
import server
import test_trip_proximity as fixtures
import test_combined_pickups as combined


class CustomerLightOrders(unittest.TestCase):
    def read(self, uid, url, light=True):
        handler = object.__new__(server.Handler)
        handler.path = url
        handler.headers = {'Authorization': 'Bearer '+str(uid)}
        if light:
            handler.headers['X-Customer-Media'] = 'lazy'
        handler.client_address = ('127.0.0.1', 0)
        result = []
        handler.respond = lambda value, code=200: result.extend((code, value))
        handler.do_GET()
        return result

    def test_light_history_and_avatar_permissions(self):
        app = fixtures.TripProximityTests()
        self.addCleanup(app.doCleanups)
        app.setUp()
        photo = 'data:image/jpeg;base64,' + base64.b64encode(random.Random(3).randbytes(400000)).decode()
        with server.connect() as db:
            db.execute("UPDATE drivers SET photo=? WHERE id=?", (photo, app.did))
            db.execute("UPDATE orders SET status='delivered',proof=? WHERE id=?", (photo,app.oid))
            for _ in range(19):
                db.execute("""INSERT INTO orders(user_id,driver_id,kind,customer,phone,area,address,payment,
                    payment_status,status,created_at) SELECT user_id,driver_id,kind,customer,phone,area,
                    address,payment,payment_status,status,created_at FROM orders WHERE id=?""",(app.oid,))
        url = '/api/state?customer_catalog=compact&catalog_format=rows'
        code, first = self.read(app.customer, url)
        self.assertEqual(code,200)
        url += '&customer_catalog_revision=' + first['customer_catalog_revision']
        _, old = self.read(app.customer,url,False)
        code, new = self.read(app.customer,url)
        self.assertEqual(code,200)
        self.assertEqual(len(new['orders']),20)
        self.assertTrue(new['customer_catalog_unchanged'])
        self.assertTrue(all(o['lazy_driver_photo'] and not o['driver_photo'] for o in new['orders']))
        self.assertTrue(next(o for o in new['orders'] if o['id']==app.oid)['has_proof'])
        self.assertEqual([o['id'] for o in old['orders']], [o['id'] for o in new['orders']])
        def size(v):
            return len(gzip.compress(json.dumps(v,ensure_ascii=False,separators=(',',':')).encode(),compresslevel=3))
        before,after = size(old),size(new)
        print('Customer history gzip bytes',before,after)
        self.assertLess(after,before//10)
        avatar = '/api/order/driver-avatar?order_id='+str(app.oid)
        self.assertEqual(self.read(app.customer,avatar),[200,{'photo':photo}])
        self.assertEqual(self.read(app.driver,avatar)[0],401)
        with server.connect() as db:
            db.execute("UPDATE orders SET user_id=? WHERE id=?", (app.owner,app.oid))
        self.assertEqual(self.read(app.customer,avatar)[0],404)

    def test_lost_response_and_replay(self):
        f = combined.CombinedPickupTests()
        self.addCleanup(f.doCleanups)
        f.setUp()
        app = f.app
        app.post(app.owner,f.settings,{'amount':5})
        payload = dict(f.order,delivery_quote=f.quote()[1]['quote_token'])
        app.post(app.customer,'/api/order',payload)  # response lost
        url = '/api/order/submission?request_id=' + payload['client_request_id']
        code,found = self.read(app.customer,url)
        self.assertEqual(code,200)
        again = app.post(app.customer,'/api/order',payload)
        self.assertTrue(again['duplicate'])
        self.assertEqual(again['id'],found['order_id'])
        with server.connect() as db:
            self.assertEqual(db.execute('SELECT count(*) FROM orders WHERE client_request_id=?',
                                        (payload['client_request_id'],)).fetchone()[0],1)
            for item in f.items:
                self.assertEqual(db.execute('SELECT stock FROM products WHERE id=?',
                                            (item['product_id'],)).fetchone()[0],2)
