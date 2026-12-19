import unittest
from unittest.mock import patch

import server
import test_store_handoff as fixtures


class CombinedPickupTests(unittest.TestCase):
    def setUp(self):
        fixture = fixtures.StoreHandoffTest()
        self.addCleanup(fixture.doCleanups)
        fixture.setUp()
        self.fixture = fixture
        self.app = fixture.app
        with server.connect() as db:
            db.execute("DELETE FROM orders WHERE id=?", (self.app.oid,))
            db.execute("UPDATE merchants SET lon=31.275 WHERE id=?", (fixture.other_store,))
            self.items = [
                {'product_id': db.execute("""INSERT INTO products(name,category,price,stock,active,merchant_id)
                    VALUES(?,'سوبر ماركت',20,3,1,?)""", (name, merchant)).lastrowid, 'quantity': 1}
                for name, merchant in [('First item',fixture.store), ('Second item',fixture.other_store)]
            ]
        self.settings = '/api/extra-pickup-fee'
        self.app.post(self.app.owner, '/api/delivery-rate', {'base_km':3,'base_fee':10,'extra_rate':5})
        self.order = {
            'kind':'products', 'merchant_id':fixture.store, 'pickup_merchant_ids':[fixture.store,fixture.other_store],
            'items':self.items, 'payment':'cash', 'area':server.AREAS[0], 'address':'Test address',
            'latitude':29.86, 'longitude':31.28, 'client_request_id':'combined-1',
        }
        route = patch.object(server, 'road_km', return_value=2)
        route.start()
        self.addCleanup(route.stop)

    def quote(self, order=None):
        return self.app.request(self.app.customer,'/api/delivery-quote',order or self.order)

    def test_delivery_uses_one_driver_and_one_payment_for_both_stops(self):
        f, app = self.fixture, self.app
        self.assertEqual(app.request(app.customer,self.settings,{'amount':5})[0],403)
        self.assertEqual(self.quote()[0],400)
        app.post(app.owner,self.settings,{'amount':5})
        code, quote = self.quote()
        self.assertEqual(code,200,quote)
        self.assertEqual((quote['fee'],quote['extra_pickup_cents']),(15,500))
        payload = dict(self.order,delivery_quote=quote['quote_token'])
        saved = app.post(app.customer,'/api/order',payload)
        oid = saved['id']
        self.assertEqual(saved['total'],55)
        self.assertEqual(app.request(app.owner,"/api/state")[1]["orders"][0]["shop_cents"],{f.store:2000,f.other_store:2000})
        self.assertNotIn("shop_cents",app.request(app.customer,"/api/state")[1]["orders"][0])
        self.assertTrue(app.post(app.customer,'/api/order',payload)['duplicate'])
        for user, name in [(f.store_user,'First item'),(f.other_user,'Second item')]:
            alerts = app.request(user,'/api/store/order-alerts')[1]['orders']
            self.assertEqual([order['id'] for order in alerts],[oid])
            order = app.request(user,'/api/store/orders')[1]['orders'][0]
            self.assertEqual([line['name'] for line in order['items']],[name])
            app.post(user,'/api/store/ready',{'id':oid})
            if user==f.store_user:
                self.assertEqual(app.request(app.driver,'/api/driver/offers')[1]['offers'],[])
        app.post(app.driver,'/api/order/action',{'id':oid,'action':'accept_offer'})
        qr_codes = [app.request(user,'/api/store/orders')[1]['orders'][0]['pickup_qr']
                    for user in (f.store_user,f.other_user)]
        photo = 'data:image/png;base64,iVBORw0KGgo='
        scan = {'id':oid,'action':'store_qr_pickup','pickup_photo':photo}
        self.assertEqual(app.request(app.driver,'/api/order/action',dict(scan,qr=qr_codes[1]))[0],400)
        app.post(app.driver,'/api/order/action',dict(scan,qr=qr_codes[0]))
        driver_order = app.request(app.driver,'/api/state')[1]['orders'][0]
        self.assertEqual(driver_order['merchant_name'],'Other Store')
        self.assertEqual(driver_order['pickup_lon'],31.275)
        self.assertEqual([stop['collected'] for stop in driver_order['pickup_stops']],[1,0])
        delivery = {'id':oid,'action':'delivered','delivery_photo':photo,'cash_collected':True}
        self.assertEqual(app.request(app.driver,'/api/order/action',delivery)[0],400)
        app.post(app.driver,'/api/order/action',dict(scan,qr=qr_codes[0]))
        self.assertEqual(app.post(app.driver,'/api/order/action',dict(scan,qr=qr_codes[1]))['status'],'on_way')
        app.post(app.driver,'/api/order/action',delivery)
        for uid, path in ((app.owner,'/api/state?admin_catalog=summary'),
                          (app.customer,'/api/state?customer_catalog=compact'),
                          (app.driver,'/api/state?driver_view=history')):
            code, snapshot = app.request(uid, path)
            self.assertEqual(code, 200)
            order = next(row for row in snapshot['orders'] if row['id']==oid)
            self.assertEqual((order['order_number'],order['status'],order['total'],order['delivery_fee']),
                             (saved['order_number'],'delivered',55,15))
            if uid==app.owner:
                stats = next(d for d in snapshot['daily_stats']['drivers'] if d['id']==app.did)
                self.assertEqual((stats['delivered_today'],stats['amount_today']), (1,55))
        for user in (f.store_user,f.other_user):
            data = app.request(user,'/api/store/orders')[1]
            store_order = data['orders'][0]
            self.assertEqual((store_order['order_number'],store_order['status'],store_order['products_cents']),
                             (saved['order_number'],'delivered',2000))
            self.assertTrue(data['orders'][0]['picked_up_at'])
            self.assertEqual(data['wallet']['balance_cents'],2000)

    def test_rejects_distant_cross_area_and_changed_fee(self):
        app = self.app
        app.post(app.owner,self.settings,{'amount':5})
        code, quote = self.quote()
        self.assertEqual(code,200,quote)
        self.assertEqual(self.quote(dict(self.order,pickup_merchant_ids=[]))[1]['fee'],10)
        for column, value, original in [('area','B','A'),('lon',31.31,31.275)]:
            with server.connect() as db:
                db.execute(f'UPDATE merchants SET {column}=? WHERE id=?',(value,self.fixture.other_store))
            self.assertEqual(self.quote()[0],400)
            with server.connect() as db:
                db.execute(f'UPDATE merchants SET {column}=? WHERE id=?',(original,self.fixture.other_store))
        app.post(app.owner,self.settings,{'amount':7.5})
        self.assertEqual(app.request(app.customer,'/api/order',dict(self.order,delivery_quote=quote['quote_token']))[0],400)
        self.assertEqual(self.quote()[1]['fee'],17.5)
