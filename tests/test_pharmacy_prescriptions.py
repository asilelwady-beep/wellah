import json
import threading
import unittest
from unittest.mock import patch
from urllib.request import Request, urlopen

import server
import test_trip_proximity as fixtures
import test_store_handoff as store_fixtures

PNG = ('data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwC'
       'AAAAC0lEQVR42mP8/x8AAwMCAO+/iioAAAAASUVORK5CYII=')


class PharmacyPrescriptions(unittest.TestCase):
    def setUp(self):
        self.app = fixtures.TripProximityTests()
        self.app.setUp()
        self.addCleanup(self.app.doCleanups)
        with server.connect() as db:
            db.execute("UPDATE categories SET active=1 WHERE name='أدوية'")
            db.execute('UPDATE area_fees SET fee=30 WHERE area=?', (server.AREAS[0],))
            self.pharmacy, self.other, self.unlinked, self.market = [
                db.execute('INSERT INTO merchants(name,category,area,address,lat,lon) VALUES (?,?,?,?,?,?)',
                           (name, category, server.AREAS[0], 'عنوان المتجر', 29.85, 31.27)).lastrowid
                for name, category in [('صيدلية النور', 'أدوية'), ('صيدلية أخرى', 'أدوية'),
                                       ('صيدلية بدون حساب', 'أدوية'), ('سوبر ماركت', 'سوبر ماركت')]
            ]
            self.product = db.execute('''INSERT INTO products(name,category,price,stock,merchant_id,catalog_preview)
                VALUES ('صنف طبي','أدوية',10,10,?,1)''', (self.pharmacy,)).lastrowid
        self.store_user = store_fixtures.StoreHandoffTest.account(self, self.pharmacy, 'pharmacytest')
        self.other_user = store_fixtures.StoreHandoffTest.account(self, self.other, 'otherpharmacy')

    def payload(self, **overrides):
        return {'client_request_id':'test-prescription', 'kind':'products', 'area':server.AREAS[0],
                'payment':'cash', 'address':'عنوان العميل', 'latitude':29.85, 'longitude':31.27,
                'merchant_id':self.pharmacy, 'prescription_only':True, 'items':[],
                'prescription':PNG, **overrides}

    def current(self, actor):
        return self.app.request(actor, '/api/store/orders?view=current')[1]['orders']

    def customer_order(self, oid):
        orders = self.app.request(self.app.customer, '/api/state')[1]['orders']
        return next(order for order in orders if order['id']==oid)

    def reply(self, oid, **data):
        return self.app.request(self.store_user, '/api/store/prescription-reply', {'id':oid, **data})

    def test_pharmacy_strip_pricing(self):
        path = '/api/store/products'
        request = self.app.request
        data = dict(action='add', name='صنف شرائط', price=100, stock=5, strips_per_box=3)
        for invalid in (dict(strips_per_box=-1), dict(strips_per_box=1.5),
                        dict(sale_step_grams=100), dict(price=0.01)):
            self.assertEqual(request(self.store_user, path, {**data, **invalid})[0], 400)
        self.app.post(self.store_user, path, data)
        result = request(self.store_user, path)[1]
        self.assertTrue(result['pharmacy'])
        item = result['items'][0]
        self.assertEqual(item['strips_per_box'], 3)
        self.assertFalse(item['sold_by_weight'])
        self.app.post(self.store_user, path, dict(data, action='edit', id=item['id'], strips_per_box=4))
        self.assertEqual(request(self.store_user, path)[1]['items'][0]['strips_per_box'], 4)
        self.check_catalog(server.without_health_catalog(request(self.app.customer, '/api/state')[1]))
        market = store_fixtures.StoreHandoffTest.account(self, self.market, 'markettest')
        self.assertFalse(request(market, path)[1]['pharmacy'])
        self.assertEqual(request(market, path, data)[0], 400)
        self.app.post(market, path, dict(data, strips_per_box=0, sale_step_grams=250))

    def test_catalog_shows_pharmacies_with_accounts_and_hides_medicine_products(self):
        with server.ThreadingHTTPServer(('127.0.0.1', 0), server.Handler) as http:
            thread = threading.Thread(target=http.serve_forever, daemon=True)
            thread.start()
            try:
                base = 'http://127.0.0.1:'+str(http.server_port)
                for path, actor in [('/api/catalog', 0), ('/api/catalog?customer_catalog=compact', 0),
                                    ('/api/state', self.app.customer)]:
                    with self.subTest(path=path), urlopen(Request(base+path, headers={'Authorization':'Bearer '+str(actor)})) as response:
                        self.check_catalog(json.load(response))
            finally:
                http.shutdown()
                thread.join()

    def check_catalog(self, catalog):
        self.assertIn('أدوية', [c['name'] for c in catalog['categories']])
        shops = {shop['id']:shop for shop in catalog['merchants']}
        self.assertTrue(shops[self.pharmacy]['accepts_prescriptions'])
        self.assertNotIn(self.unlinked, shops)
        for key in ('products', 'draft_catalog'):
            self.assertFalse(any(p['category']=='أدوية' or p['requires_prescription'] for p in catalog[key]))

    def test_rejects_uploads_outside_selected_active_pharmacy(self):
        for changes in ({'merchant_id':self.market}, {'merchant_id':self.unlinked},
                        {'shop_anywhere':True}, {'catalog_order':True}, {'kind':'custom'},
                        {'prescription':'data:image/svg+xml;base64,AAAA'}, {'prescription':''},
                        {'items':[{'product_id':self.product,'quantity':1}]},
                        {'prescription_only':False}, {'prescription_only':False,'prescription':'',
                         'items':[{'product_id':self.product,'quantity':1}]}):
            with self.subTest(changes=changes):
                status, response = self.app.request(self.app.customer, '/api/order', self.payload(**changes))
                self.assertEqual(status, 400, response)

    def test_selected_pharmacy_quotes_available_items_then_prepares(self):
        app = self.app
        path = '/api/order'
        sent = app.post(app.customer, path, self.payload())
        oid = sent['id']
        self.assertEqual(sent['status'], 'medicine_review')
        self.assertEqual(app.post(app.customer, path, self.payload())['id'], oid)
        photo_path = '/api/store/prescription?id='+str(oid)
        self.assertEqual(app.request(self.store_user, photo_path), [200, {'image': PNG}])
        self.assertEqual(app.request(self.other_user, photo_path)[0], 404)
        self.assertEqual(app.request(app.customer, photo_path)[0], 403)
        self.assertEqual(app.request(app.driver, photo_path)[0], 403)
        self.assertNotIn('prescription', self.customer_order(oid))
        self.assertTrue(self.current(self.store_user)[0]['can_reply_prescription'])
        self.assertEqual(self.current(self.other_user), [])
        notice = app.request(self.store_user, '/api/store/order-alerts')[1]['orders'][0]
        self.assertEqual(notice['order_id'], oid)
        self.assertEqual(notice['id'], -(oid * 8 + 1))
        self.assertEqual(app.request(self.store_user, '/api/store/ready', {'id':oid})[0], 404)

        note = 'الصنف الثاني غير متوفر. السعر للصنف الأول فقط.'
        quote = {'id':oid, 'action':'quote', 'products_amount':'125.50', 'note':note}
        self.assertEqual(app.request(self.other_user, '/api/store/prescription-reply', quote)[0], 404)
        self.assertEqual(app.request(self.store_user, '/api/store/prescription-reply', quote)[0], 200)
        self.assertEqual(app.request(self.store_user, '/api/store/prescription-reply', quote)[0], 409)
        proposed = self.customer_order(oid)
        self.assertEqual((proposed['status'], proposed['pharmacy_reply'], proposed['total']),
                         ('quote_pending', note, 155.50))
        self.assertIsNone(proposed['driver_id'])
        self.assertFalse(self.current(self.store_user)[0]['can_prepare'])
        app.post(app.customer, '/api/order/action', {'id':oid, 'action':'accept_quote'})
        self.assertTrue(self.current(self.store_user)[0]['can_prepare'])
        self.assertEqual(self.current(self.store_user)[0]['products_cents'], 12550)
        app.post(self.store_user, '/api/store/ready', {'id':oid})
        self.assertIn('pickup_qr', self.current(self.store_user)[0])
        self.assertEqual(app.request(self.store_user, photo_path)[0], 404)

    def test_pharmacy_can_explain_why_it_cannot_fill_prescription(self):
        oid = self.app.post(self.app.customer, '/api/order', self.payload())['id']
        self.assertEqual(self.reply(oid, action='unavailable', note='  ')[0], 400)
        self.assertEqual(self.reply(oid, action='unavailable', note='الصورة غير واضحة')[0], 200)
        order = self.customer_order(oid)
        self.assertEqual((order['status'], order['pharmacy_reply'], order['total']),
                         ('cancelled', 'الصورة غير واضحة', 0))
        self.assertEqual(self.current(self.store_user), [])
        self.assertEqual(self.app.request(self.store_user, '/api/store/prescription?id='+str(oid))[0], 404)

    def test_distance_shipping_rate_is_preserved_when_pharmacy_replies(self):
        with server.connect() as db:
            for key,value in [('delivery_base_km','3'),('delivery_base_fee','30'),('delivery_extra_rate','5')]:
                db.execute('UPDATE settings SET value=? WHERE key=?', (value,key))
        data = self.payload()
        with patch('server.road_km', return_value=4.2):
            shipping = self.app.post(self.app.customer, '/api/delivery-quote', data)
        oid = self.app.post(self.app.customer, '/api/order', {**data,'delivery_quote':shipping['quote_token']})['id']
        self.assertEqual(self.reply(oid, action='quote', products_amount='60')[0], 200)
        order = self.customer_order(oid)
        self.assertEqual((order['delivery_fee'], order['total']), (40, 100))
