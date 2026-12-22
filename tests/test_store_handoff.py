import base64
import hashlib
import io
import json
from threading import Thread
import time
import unittest
import wave
from http.cookies import SimpleCookie
from pathlib import Path
from unittest.mock import Mock, patch
from urllib.request import Request, urlopen

import chat_notifications
import server
import test_trip_proximity as fixtures


class StoreHandoffTest(unittest.TestCase):
    def setUp(self):
        self.app = fixtures.TripProximityTests()
        self.app.setUp()
        self.addCleanup(self.app.doCleanups)
        with server.connect() as db:
            self.store = db.execute("""INSERT INTO merchants(name,category,area,address,lat,lon)
                VALUES ('Test Store','سوبر ماركت','A','Pickup',29.85,31.27)""").lastrowid
            self.other_store = db.execute("""INSERT INTO merchants(name,category,area,address,lat,lon)
                VALUES ('Other Store','سوبر ماركت','A','Other pickup',29.85,31.27)""").lastrowid
            db.execute("UPDATE drivers SET lat=29.85,lon=31.27,location_at=? WHERE id=?", (server.now(), self.app.did))
            db.execute("""UPDATE orders SET status='new',driver_id=NULL,offer_until=NULL,
                merchant_id=?,pickup_lat=29.85,pickup_lon=31.27 WHERE id=?""", (self.store, self.app.oid))
        self.store_user = self.account(self.store, 'teststore')
        self.other_user = self.account(self.other_store, 'otherstore')

    def account(self, merchant, username):
        password = 'store-test-only'
        self.app.post(self.app.owner, '/api/admin/store-account',
                      {'merchant_id': merchant, 'username': username, 'password': password})
        result = self.app.post(0, '/api/login',
                               {'phone': username, 'password': password, 'expected_role': 'merchant'})
        self.assertEqual(result['role'], 'merchant')
        with server.connect() as db:
            uid = db.execute('SELECT id FROM users WHERE username=?', (username,)).fetchone()[0]
            digest = hashlib.sha256(str(uid).encode()).hexdigest()
            db.execute('INSERT INTO sessions VALUES(?,?,?)', (digest, uid, int(time.time()) + 3600))
        return uid

    def test_offer_identifies_pickup_without_disclosing_addresses(self):
        app = self.app
        with server.connect() as db:
            db.execute("UPDATE merchants SET name='البقالة الجديدة',area='ميت رهينة' WHERE id=?", (self.store,))
        app.post(self.store_user, '/api/store/ready', {'id':app.oid})
        for path, key in [('/api/driver/offers','offers'),('/api/state','orders')]:
            offer = app.request(app.driver,path)[1][key][0]
            self.assertEqual(offer['pickup_label'],'سوبر ماركت البقالة الجديدة بميت رهينة')
            self.assertFalse({'address','phone','customer','merchant_address','pickup_lat','pickup_lon'} & offer.keys())

    def test_startup_orders_exclude_history_and_wallet_matches_full_response(self):
        app = self.app
        with server.connect() as db:
            db.execute("UPDATE orders SET status='on_way',total=60,delivery_fee=30 WHERE id=?", (app.oid,))
            for status in ('delivered', 'cancelled', 'returning'):
                db.execute("""INSERT INTO orders(user_id,merchant_id,kind,customer,phone,area,address,payment,
                    payment_status,status,total,delivery_fee,created_at)
                    VALUES(?,?,'products','Test','0','A','Destination','cash','confirmed',?,60,30,?)""",
                           (app.customer, self.store, status, server.now()))
            db.execute("""INSERT INTO order_items(order_id,name,quantity,unit_price,unit,line_cents)
                VALUES(?,'Current product',1,25,'قطعة',2500)""", (app.oid,))
        path = '/api/store/orders'
        full = app.request(self.store_user, path)[1]
        current = app.request(self.store_user, path+'?view=current')[1]
        history = app.request(self.store_user, path+'?view=history')[1]
        wallet = app.request(self.store_user, path+'?view=wallet')[1]['wallet']
        self.assertEqual([order['status'] for order in current['orders']], ['returning', 'on_way'])
        self.assertEqual([order['status'] for order in history['orders']], ['cancelled', 'delivered'])
        self.assertEqual(current['orders'][1]['items'][0]['name'], 'Current product')
        self.assertNotIn('wallet', current)
        self.assertEqual(wallet, full['wallet'])
        self.assertEqual(wallet, {'balance_cents': 3000, 'pending_cents': 2500})
        for view in ('current', 'history', 'wallet'):
            self.assertEqual(app.request(app.customer, path+'?view='+view)[0], 403)

    def test_new_order_alerts_use_dashboard_tone_and_stay_with_the_store(self):
        app = self.app
        path = '/api/store/order-alerts'
        settings = '/api/admin/notification-tones'
        self.assertEqual(app.request(self.store_user, path)[1]['notification_tone'], 'clear')
        self.assertEqual(app.request(app.customer, path)[0], 403)
        tones = {'customer': 'soft', 'driver': 'clear', 'merchant': 'bell'}
        self.assertEqual(app.request(self.store_user, settings, tones)[0], 403)
        self.assertEqual(app.request(app.owner, settings, {**tones, 'merchant': 'unknown'})[0], 400)
        app.post(app.owner, settings, tones)
        app.post(app.owner, settings, {'customer': 'bright', 'driver': 'pulse'})

        self.assertEqual(app.request(self.store_user, '/api/store/orders')[1]['notification_tone'], 'bell')
        self.assertEqual(app.request(self.store_user, path)[1]['notification_tone'], 'bell')
        repeat = {'count': 3, 'interval_seconds': 7}
        app.post(app.owner, settings, {**tones, 'repeats': {'merchant': repeat}})
        self.assertEqual(app.request(self.store_user, path)[1]['notification_repeat'], repeat)
        self.assertEqual(app.request(self.store_user, '/api/store/orders')[1]['notification_repeat'], repeat)
        self.assertEqual([order['id'] for order in app.request(self.store_user, path)[1]['orders']], [app.oid])
        self.assertEqual(app.request(self.other_user, path)[1]['orders'], [])
        with server.connect() as db:
            db.execute("UPDATE orders SET status='cancelled' WHERE id=?", (app.oid,))
        self.assertEqual(app.request(self.store_user, path)[1]['orders'], [])

        handler = object.__new__(server.Handler)
        handler.path = '/notification-audio/bell.wav'
        handler.headers = {}
        handler.send_response = Mock()
        handler.send_header = Mock()
        handler.end_headers = Mock()
        handler.wfile = io.BytesIO()
        handler.do_GET()
        handler.send_header.assert_any_call('Content-Type', 'audio/wav')
        self.assertEqual(handler.wfile.getvalue(), (server.TONE_AUDIO / 'tone_bell.wav').read_bytes())

    def test_owner_uploads_and_assigns_custom_notification_audio(self):
        app = self.app
        upload = '/api/admin/notification-audio'
        settings = '/api/admin/notification-tones'
        with io.BytesIO() as buffer:
            with wave.open(buffer, 'wb') as writer:
                writer.setparams((1, 2, 24000, 0, 'NONE', 'not compressed'))
                writer.writeframes(b'\x00\x01' * 240)
            wav = buffer.getvalue()
        payload = {'name': 'نغمة من الجهاز', 'audio': base64.b64encode(wav).decode('ascii')}
        self.assertEqual(app.request(self.store_user, upload, payload)[0], 403)
        self.assertEqual(app.request(app.driver, upload, payload)[0], 403)
        self.assertEqual(app.request(app.owner, upload, {**payload, 'audio': 'YWJj'})[0], 400)
        tone = app.post(app.owner, upload, payload)['tone']
        self.assertEqual(app.post(app.owner, upload, payload)['tone'], tone)
        self.assertEqual(app.request(app.owner, '/api/state')[1]['custom_notification_tones'], [tone])
        selected = {'customer': tone['id'], 'driver': tone['id'], 'merchant': tone['id']}
        self.assertEqual(app.request(app.owner, settings, {**selected, 'merchant': 'custom-' + '0' * 64})[0], 400)
        app.post(app.owner, settings, selected)
        for uid, path in [(app.customer, '/api/customer-sync?since=0'), (app.driver, '/api/driver/offers'),
                          (self.store_user, '/api/store/order-alerts')]:
            self.assertEqual(app.request(uid, path)[1]['notification_tone'], tone['id'])

        handler = object.__new__(server.Handler)
        handler.path = f"/notification-audio/{tone['id']}.wav"
        handler.headers = {'Range': 'bytes=0-43'}
        handler.send_response = Mock()
        handler.send_header = Mock()
        handler.end_headers = Mock()
        handler.wfile = io.BytesIO()
        handler.do_GET()
        handler.send_response.assert_called_once_with(206)
        handler.send_header.assert_any_call('Content-Range', f'bytes 0-43/{len(wav)}')
        self.assertEqual(handler.wfile.getvalue(), wav[:44])

    def test_publish_offer_card_and_buy_at_pack_price(self):
        app = self.app
        raw = (Path(__file__).resolve().parents[1] / 'banner-art/care.jpg').read_bytes()
        offer = {'action': 'create', 'title': 'عرض سمك 2 كيلو بـ149.50 جنيه',
                 'price': '149.50', 'stock': '2',
                 'image': 'data:image/jpeg;base64,' + base64.b64encode(raw).decode()}
        path = '/api/store/offers'
        status, result = app.request(self.store_user, path, offer)
        self.assertEqual(status, 200, result)
        status, catalog = app.request(app.customer, '/api/catalog')
        self.assertEqual(status, 200, catalog)
        card = next(item for item in catalog['banner_offers'] if item['title'] == offer['title'])
        self.assertEqual(card['detail'], '')
        self.assertTrue(card['image'].startswith('/banner-image/'))
        self.assertEqual(card['purchase']['merchant_id'], self.store)
        self.assertTrue(card['purchase']['available'])
        pid = card['purchase']['product_id']
        product = next(item for item in catalog['products'] if item['id'] == pid)
        self.assertEqual((product['price'], product['stock'], product['offer_pack']), (149.5, 2, 1))
        order = {'kind': 'products', 'merchant_id': self.store, 'payment': 'cash',
                 'items': [{'product_id': pid, 'quantity': 1}], 'area': server.AREAS[0],
                 'address': 'Test customer address', 'latitude': 29.8, 'longitude': 31.2}
        with patch.object(server, 'fetch_road_km', return_value=3):
            with server.connect() as db:
                db.executemany('INSERT OR REPLACE INTO settings(key,value) VALUES (?,?)',
                               [('delivery_base_km', '3'), ('delivery_base_fee', '30'), ('delivery_extra_rate', '5')])
                order['delivery_quote'] = server.quote_delivery(db, app.customer, order)['quote_token']
            payload = {**order, 'client_request_id': 'merchant-offer-card'}
            status, result = app.request(app.customer, '/api/order', payload)
            self.assertEqual(status, 200, result)
            status, replay = app.request(app.customer, '/api/order', payload)
            self.assertEqual(status, 200, replay)
            self.assertTrue(replay['duplicate'])
            self.assertEqual(replay['order_number'], result['order_number'])
            # Force repeated collisions on the fast path and verify the fallback.
            with patch.object(server.secrets, 'randbelow', return_value=result['order_number']-1000), \
                    patch.object(server.secrets, 'choice', side_effect=min) as choose:
                status, second = app.request(app.customer, '/api/order', {**payload, 'client_request_id': 'second-order'})
            self.assertEqual(status, 200, second)
            self.assertNotIn(result['order_number'], choose.call_args.args[0])
        self.assertTrue(1000 <= result['order_number'] <= 9999)
        self.assertNotEqual(second['order_number'], result['order_number'])
        for user, path in [(app.owner, '/api/state'), (app.customer, '/api/state'),
                           (self.store_user, '/api/store/orders')]:
            status, state = app.request(user, path)
            self.assertEqual(status, 200, state)
            saved = next(o for o in state['orders'] if o['id'] == result['id'])
            self.assertEqual(saved['order_number'], result['order_number'])
        with server.connect() as db:
            item = db.execute('SELECT unit_price,stock_quantity FROM order_items WHERE order_id=?',
                              (result['id'],)).fetchone()
            self.assertEqual(tuple(item), (149.5, 1))
            self.assertEqual(db.execute('SELECT stock FROM products WHERE id=?', (pid,)).fetchone()[0], 0)

    def test_new_offer_notifies_only_subscribed_customers(self):
        app = self.app
        with server.connect() as db:
            db.execute("INSERT INTO chat_push_key VALUES (1,'test','test')")
            for user, role, enabled in [(app.customer, 'customer', 1), (app.customer, 'customer', 0),
                                         (app.driver, 'driver', 1)]:
                db.execute("""INSERT INTO chat_push_devices(endpoint,role,user_id,session_hash,subscription,offers_enabled)
                    VALUES (?,?,?,?,?,?)""", (str(user)+str(enabled),role,user,hashlib.sha256(str(user).encode()).hexdigest(),
                                              '{}',enabled))
            product = db.execute("""INSERT INTO products(name,category,price,stock,active,merchant_id)
                VALUES ('Test Juice','سوبر ماركت',25,5,1,?)""",(self.store,)).lastrowid
        post = {'action':'save','product_id':product,'title':'عرض العصير'}
        app.post(self.store_user,'/api/store/offers',post)
        def publication():
            catalog = app.request(app.customer,'/api/catalog')[1]
            return next(o['publication_id'] for o in catalog['banner_offers']
                        if o['purchase']['product_id']==product)
        first = publication()
        app.post(self.store_user,'/api/store/offers',{**post,'title':'عرض العصير اليوم'})
        self.assertEqual(publication(),first)
        send = Mock()
        self.assertTrue(chat_notifications.deliver_offer(server.connect,send))
        self.assertFalse(chat_notifications.deliver_offer(server.connect,send))
        send.assert_called_once()
        payload = json.loads(send.call_args.kwargs['data'])
        self.assertEqual((payload['product'],payload['merchant'],payload['title']),
                         (product,self.store,'عرض العصير اليوم'))
        remove = {**post,'action':'remove'}
        app.post(self.store_user,'/api/store/offers',remove)
        app.post(self.store_user,'/api/store/offers',post)
        self.assertNotEqual(publication(),first)
        app.post(self.store_user,'/api/store/offers',remove)
        self.assertFalse(chat_notifications.deliver_offer(server.connect,send))
        send.assert_called_once()

    def test_merchant_discount_updates_customer_prices_and_checkout(self):
        app = self.app
        with server.connect() as db:
            product_id, unselected_id, other_id = [
                db.execute("""INSERT INTO products(name,category,price,stock,active,merchant_id)
                              VALUES('Test Juice','سوبر ماركت',101.25,5,1,?)""", (shop,)).lastrowid
                for shop in (self.store, self.store, self.other_store)
            ]
            db.executemany('INSERT OR REPLACE INTO settings(key,value) VALUES (?,?)',
                           [('delivery_base_km','3'), ('delivery_base_fee','30'), ('delivery_extra_rate','5')])
        path = '/api/store/offers'
        compact = '/api/catalog?customer_catalog=compact'
        first = app.request(app.customer, compact)[1]
        products_path = '/api/store/products'
        store_snapshot = app.request(self.store_user, products_path)[1]
        conditional_path = products_path + '?revision=' + store_snapshot['revision']
        self.assertTrue(app.request(self.store_user, conditional_path)[1]['unchanged'])
        payload = {'action':'product-discount', 'percent':10, 'merchant_id':self.other_store}
        self.assertEqual(app.request(app.customer, path, payload)[0], 403)
        self.assertEqual(app.request(self.store_user, path, {**payload,'percent':100})[0], 400)
        self.assertEqual(app.request(self.store_user, path, payload), [200, {'product_discount_percent':10}])
        self.assertEqual(app.request(self.other_user, path)[1]['product_discount_percent'], 0)
        store_after = app.request(self.store_user, conditional_path)[1]
        self.assertEqual(next(p['discounted_price'] for p in store_after['items'] if p['id']==product_id), 91.13)
        latest = app.request(app.customer, compact + '&customer_catalog_revision=' + first['customer_catalog_revision'])[1]
        self.assertFalse(latest['customer_catalog_unchanged'])
        prices = {p['id']:p['price'] for p in latest['products']}
        self.assertEqual((prices[product_id],prices[other_id]), (91.13,101.25))
        self.assertEqual(latest['banner_offers'][0]['purchase']['merchant_id'], self.store)
        since = first['customer_live_revision']
        self.assertTrue(app.request(app.customer, f'/api/customer-sync?since={since}')[1]['reload_state'])
        selected_path = '/api/store/discounts'
        selected = {'percent':10, 'product_ids':[product_id]}
        self.assertEqual(app.request(self.store_user,selected_path)[1]['product_ids'],None)
        self.assertEqual(app.request(self.store_user,selected_path,{**selected,'product_ids':[]})[0],400)
        self.assertEqual(app.request(self.store_user,selected_path,{**selected,'product_ids':[other_id]})[0],400)
        self.assertEqual(app.request(self.store_user,selected_path,selected),[200,selected])
        settings = app.request(self.store_user,selected_path)[1]
        self.assertEqual(settings['product_ids'],[product_id])
        self.assertEqual({p['id'] for p in settings['items']},{product_id,unselected_id})
        catalog = app.request(app.customer,compact)[1]
        prices = {p['id']:p['price'] for p in catalog['products']}
        self.assertEqual([prices[pid] for pid in (product_id,unselected_id,other_id)],[91.13,101.25,101.25])
        displayed = {p['id']:p for p in catalog['products']}
        self.assertEqual((displayed[product_id]['original_price'],displayed[product_id]['discount_percent']),(101.25,10))
        self.assertNotIn('original_price',displayed[unselected_id])
        self.assertIn('منتجات مختارة',catalog['banner_offers'][0]['title'])
        order = {'kind':'products', 'merchant_id':self.store, 'payment':'cash',
                 'items':[{'product_id':product_id,'quantity':2},{'product_id':unselected_id,'quantity':1}], 'area':server.AREAS[0],
                 'address':'Test customer address', 'latitude':29.8, 'longitude':31.2,
                 'client_request_id':'merchant-percentage-test'}
        with patch.object(server,'fetch_road_km',return_value=3):
            with server.connect() as db:
                order['delivery_quote'] = server.quote_delivery(db, app.customer, order)['quote_token']
            self.assertEqual(app.request(app.customer,'/api/order',{**order,'expected_subtotal_cents':30375})[0],409)
            status, result = app.request(app.customer,'/api/order',{**order,'expected_subtotal_cents':28351})
        self.assertEqual(status,200,result)
        with server.connect() as db:
            rates = dict(db.execute('SELECT product_id,unit_price FROM order_items WHERE order_id=?',(result['id'],)))
            self.assertEqual(rates,{product_id:91.13,unselected_id:101.25})
            self.assertEqual(db.execute('SELECT total FROM orders WHERE id=?',(result['id'],)).fetchone()[0],313.51)
            self.assertEqual(db.execute('SELECT price FROM products WHERE id=?',(product_id,)).fetchone()[0],101.25)
        self.assertEqual(app.request(self.store_user,selected_path,{'percent':0})[0],200)
        restored = app.request(app.customer,compact)[1]
        restored_product = next(p for p in restored['products'] if p['id']==product_id)
        self.assertEqual(restored_product['price'],101.25)
        self.assertNotIn('original_price',restored_product)
        self.assertFalse(any(o.get('purchase',{}).get('merchant_id')==self.store for o in restored['banner_offers']))

    def test_discount_screen_load_and_save_through_http(self):
        with server.connect() as db:
            product_id = db.execute("""INSERT INTO products(name,category,price,stock,active,merchant_id)
                VALUES('Test Oil','سوبر ماركت',100,3,1,?)""", (self.store,)).lastrowid

            unselected_id = db.execute("""INSERT INTO products(name,category,price,stock,active,merchant_id)
                VALUES('Test Rice','سوبر ماركت',100,3,1,?)""", (self.store,)).lastrowid

        class QuietHandler(server.Handler):
            def log_message(self, *_args):
                pass

        with server.ThreadingHTTPServer(('127.0.0.1', 0), QuietHandler) as http:
            thread = Thread(target=http.serve_forever, daemon=True)
            thread.start()
            def request(data=None, path='discounts'):
                url = f'http://127.0.0.1:{http.server_port}/api/store/{path}'
                body = json.dumps(data).encode() if data is not None else None
                req = Request(url, data=body, headers={'Authorization': f'Bearer {self.store_user}',
                                                      'Content-Type': 'application/json'})
                with urlopen(req, timeout=5) as response:
                    self.assertEqual(response.status, 200)
                    return json.load(response)
            try:
                self.assertEqual(request(), {'percent':0, 'product_ids':None,
                                             'items':[{'id':product_id,'name':'Test Oil'},{'id':unselected_id,'name':'Test Rice'}]})
                self.assertEqual(request({'percent':5,'product_ids':[product_id]}),
                                 {'percent':5,'product_ids':[product_id]})
                self.assertEqual(request()['percent'], 5)
                products = {p['id']:p for p in request(path='products')['items']}
                applied = products[product_id]
                self.assertEqual((applied['price'],applied['discounted_price'],applied['discount_percent']), (100,95,5))
                self.assertNotIn('discounted_price',products[unselected_id])
                self.assertEqual(request({'percent':0}), {'percent':0,'product_ids':None})
                restored = next(p for p in request(path='products')['items'] if p['id']==product_id)
                self.assertEqual(restored['price'],100)
                self.assertNotIn('discounted_price',restored)
            finally:
                http.shutdown()
                thread.join(5)

    def test_store_cookie_persists_and_logout_revokes_it(self):
        def request(path, data=None, cookie=''):
            handler = object.__new__(server.Handler)
            handler.path = path
            handler.headers = {'Authorization': 'Bearer ' + server.STORE_COOKIE_MARKER,
                               'Cookie': cookie}
            handler.client_address = ('127.0.0.1', 0)
            handler.body = lambda: data
            result = []
            handler.respond = lambda value, code=200: result.extend((code, value))
            (handler.do_GET if data is None else handler.do_POST)()
            return (*result, getattr(handler, '_session_cookie_header', ''))

        credentials = {'phone': 'teststore', 'password': 'store-test-only',
                       'expected_role': 'merchant', 'cookie_session': True}
        status, response, header = request('/api/login', credentials)
        self.assertEqual((status, response), (200, {'cookie_session': True, 'role': 'merchant'}))
        session = SimpleCookie(header)[server.STORE_COOKIE_NAME]
        self.assertTrue(session['httponly'])
        self.assertTrue(session['secure'])
        self.assertEqual(session['samesite'], 'Strict')
        self.assertEqual(session['path'], '/')
        self.assertGreater(int(session['max-age']), 86400)
        cookie = f'{session.key}={session.value}'
        status, response, _ = request('/api/store/orders', cookie=cookie)
        self.assertEqual(status, 200)
        self.assertEqual(response['wallet'], {'balance_cents': 0, 'pending_cents': 0})
        self.assertEqual(request('/api/state', cookie=cookie)[0], 403)
        status, _, header = request('/api/logout', {}, cookie)
        self.assertEqual(status, 200)
        self.assertEqual(SimpleCookie(header)[server.STORE_COOKIE_NAME]['max-age'], '0')
        self.assertEqual(request('/api/store/orders', cookie=cookie)[0], 401)

    def test_profile_shows_and_updates_only_the_signed_in_store(self):
        app = self.app
        path = '/api/store/profile'
        image = 'data:image/jpeg;base64,/9j/'
        status, profile = app.request(self.store_user, path)
        self.assertEqual(status, 200)
        self.assertEqual((profile['name'], profile['username'], profile['image']),
                         ('Test Store', 'teststore', ''))
        self.assertEqual(app.request(app.customer, path)[0], 403)
        self.assertEqual(app.request(app.customer, path, {'image': image})[0], 403)
        self.assertEqual(app.request(self.store_user, path, {'image': 'bad'})[0], 400)
        app.post(self.store_user, path, {'image': image, 'merchant_id': self.other_store})
        self.assertEqual(app.request(self.store_user, path)[1]['image'], image)
        self.assertEqual(app.request(self.other_user, path)[1]['image'], '')

    def test_unavailable_cash_item_can_be_replaced_then_removed(self):
        app = self.app
        with server.connect() as db:
            product = db.execute("""INSERT INTO products(name,category,price,stock,merchant_id)
                VALUES ('Missing product','سوبر ماركت',20,0,?)""", (self.store,)).lastrowid
            alternate = db.execute("""INSERT INTO products(name,category,price,stock,merchant_id)
                VALUES ('Replacement','سوبر ماركت',25,9,?)""", (self.store,)).lastrowid
            item = db.execute("""INSERT INTO order_items(order_id,product_id,name,quantity,unit_price,unit,stock_quantity)
                VALUES (?,?,'Missing product',2,20,'قطعة',2)""", (app.oid,product)).lastrowid
            db.execute("UPDATE orders SET total=55,delivery_fee=15,payment='cash' WHERE id=?", (app.oid,))
        report = {'id': app.oid, 'item_id': item}
        unavailable = '/api/store/unavailable'
        self.assertEqual(app.request(self.other_user, unavailable, report)[0], 404)
        app.post(self.store_user, unavailable, report)
        app.post(self.store_user, unavailable, report)
        self.assertEqual(app.request(self.store_user, '/api/store/ready', {'id':app.oid})[0],400)
        state = app.request(app.customer, '/api/state')[1]['orders'][0]
        change = state['store_unavailable']
        self.assertEqual(change['options'], [{'id':alternate,'name':'Replacement','cents':5000,'total_cents':6500}])
        decision = {**report,'revision':change['revision'],'product_id':alternate,'replacement_cents':5000,'total_cents':6500}
        self.assertEqual(app.request(app.customer, '/api/order/store-item',{**decision,'total_cents':1})[0],409)
        app.post(app.customer, '/api/order/store-item',decision)
        self.assertEqual(app.request(app.customer, '/api/order/store-item',decision)[0],409)
        with server.connect() as db:
            self.assertEqual(db.execute('SELECT total FROM orders WHERE id=?',(app.oid,)).fetchone()[0],65)
            self.assertEqual(db.execute('SELECT stock FROM products WHERE id=?',(alternate,)).fetchone()[0],7)
            self.assertEqual(db.execute('SELECT stock FROM products WHERE id=?',(product,)).fetchone()[0],2)
        app.post(self.store_user, unavailable, report)
        change = app.request(app.customer, '/api/state')[1]['orders'][0]['store_unavailable']
        self.assertTrue(change['last_item'])
        app.post(app.customer,'/api/order/store-item',{**report,'revision':change['revision'],'total_cents':0})
        with server.connect() as db:
            self.assertEqual(tuple(db.execute('SELECT status,total FROM orders WHERE id=?',(app.oid,)).fetchone()),('cancelled',0))
            self.assertEqual(db.execute('SELECT stock FROM products WHERE id=?',(alternate,)).fetchone()[0],9)

    def test_buy_from_another_store_cancels_all_items_once(self):
        app = self.app
        with server.connect() as db:
            products = [
                db.execute("INSERT INTO products(name,category,price,stock,merchant_id) VALUES (?,?,20,0,?)",
                           (name, 'سوبر ماركت', self.store)).lastrowid
                for name in ('Missing product', 'Available product')
            ]
            items = [
                db.execute("""INSERT INTO order_items(order_id,product_id,name,quantity,unit_price,unit,stock_quantity)
                    VALUES (?,?,?,2,20,'قطعة',2)""", (app.oid, pid, f'Product {pid}')).lastrowid
                for pid in products
            ]
            db.execute("UPDATE orders SET total=95,delivery_fee=15,payment='cash' WHERE id=?", (app.oid,))
        app.post(self.store_user, '/api/store/unavailable', {'id': app.oid, 'item_id': items[0]})
        change = app.request(app.customer, '/api/state')[1]['orders'][0]['store_unavailable']
        self.assertFalse(change['last_item'])
        path = '/api/order/action'
        data = {'id':app.oid, 'action':'customer_cancel', 'unavailable_revision':change['revision'],
                'reason':'الصنف غير متوفر · شراء من متجر آخر'}
        self.assertEqual(app.request(self.other_user, path, data)[0], 403)
        self.assertEqual(app.request(app.customer, path, {**data, 'unavailable_revision':'stale'})[0], 409)
        for _ in range(2):
            self.assertEqual(app.post(app.customer, path, data)['merchant_category'], 'سوبر ماركت')
        with server.connect() as db:
            self.assertEqual(db.execute('SELECT status FROM orders WHERE id=?', (app.oid,)).fetchone()[0], 'cancelled')
            self.assertIsNone(server.pending_store_item(db, app.oid))
            for pid in products:
                self.assertEqual(db.execute('SELECT stock FROM products WHERE id=?', (pid,)).fetchone()[0], 2)

    def test_preparation_dispatch_and_verified_pickup(self):
        app = self.app
        payload = {'id': app.oid}
        with server.connect() as db:
            server.assign(db, app.oid)
            self.assertIsNone(db.execute('SELECT driver_id FROM orders WHERE id=?', (app.oid,)).fetchone()[0])
        self.assertEqual(app.request(self.other_user, '/api/store/orders')[1]['orders'], [])
        self.assertEqual(app.request(self.other_user, '/api/store/ready', payload)[0], 404)
        self.assertEqual(app.request(self.store_user, '/api/state')[0], 403)
        self.assertEqual(app.request(self.store_user, '/api/store/orders')[1]['orders'][0]['prepared'], 0)
        app.post(self.store_user, '/api/store/ready', payload)
        app.post(self.store_user, '/api/store/ready', payload)
        self.assertEqual(app.request(app.driver, '/api/driver/offers')[1]['offers'][0]['id'], app.oid)
        app.action(app.driver, 'accept_offer')
        store_order = app.request(self.store_user, '/api/store/orders')[1]['orders'][0]
        qr = store_order['pickup_qr']
        self.assertTrue(app.request(app.driver, '/api/state')[1]['orders'][0]['store_pickup_requires_qr'])
        for user in (app.customer, app.driver, app.owner):
            self.assertNotIn(qr, str(app.request(user, '/api/state')[1]))
        pickup = {**payload, 'action': 'picked_up'}
        self.assertEqual(app.request(app.driver, '/api/order/action', pickup)[0], 400)
        scan = {**payload, 'action': 'store_qr_pickup', 'qr': qr,
                'pickup_photo': 'data:image/png;base64,iVBORw0KGgo='}
        self.assertEqual(app.request(app.customer, '/api/order/action', scan)[0], 403)
        self.assertEqual(app.request(app.driver, '/api/order/action', {**scan, 'id': app.oid + 1})[0], 400)
        with server.connect() as db:
            db.execute('UPDATE orders SET driver_id=NULL WHERE id=?', (app.oid,))
            db.execute('UPDATE orders SET driver_id=? WHERE id=?', (app.did, app.oid))
        self.assertEqual(app.request(app.driver, '/api/order/action', scan)[0], 400)
        scan['qr'] = app.request(self.store_user, '/api/store/orders')[1]['orders'][0]['pickup_qr']
        app.post(app.driver, '/api/order/action', scan)
        app.post(app.driver, '/api/order/action', scan)
        for user in (app.customer, app.driver, app.owner):
            order = app.request(user, '/api/state')[1]['orders'][0]
            self.assertEqual(order['status'], 'on_way')
            self.assertEqual(sum('بمسح QR' in event['action'] for event in order['events']), 1)
        store_order = app.request(self.store_user, '/api/store/orders')[1]['orders'][0]
        self.assertEqual(store_order['status'], 'on_way')
        self.assertNotIn('pickup_qr', store_order)

    def test_withdrawn_pickup_is_reoffered_through_background_poll(self):
        app = self.app
        app.post(self.store_user, '/api/store/ready', {'id': app.oid})
        app.action(app.driver, 'accept_offer')
        route = '/api/driver/offers'
        store_route = '/api/store/orders'
        previous_qr = app.request(self.store_user, store_route)[1]['orders'][0]['pickup_qr']
        app.action(app.driver, 'withdraw_order')
        self.assertEqual(app.request(app.driver, route)[1]['offers'], [])
        with server.connect() as db:
            db.execute('UPDATE order_offer_timeouts SET retry_after=0 WHERE order_id=?',(app.oid,))
        self.assertEqual(app.request(app.driver, route)[1]['offers'][0]['id'], app.oid)
        app.action(app.driver, 'accept_offer')
        new_qr = app.request(self.store_user, store_route)[1]['orders'][0]['pickup_qr']
        self.assertNotEqual(new_qr, previous_qr)
        scan = {'id': app.oid, 'action': 'store_qr_pickup', 'qr': previous_qr,
                'pickup_photo': 'data:image/png;base64,iVBORw0KGgo='}
        self.assertEqual(app.request(app.driver, '/api/order/action', scan)[0], 400)
        app.post(app.driver, '/api/order/action', {**scan, 'qr': new_qr})

    @patch.dict('os.environ', {'WALLAHA_CASH_STORE_RETURNS':'zero_payout'})
    def test_verified_cash_store_return_without_collection(self):
        app=self.app
        app.post(self.store_user,'/api/store/ready',{'id':app.oid})
        app.action(app.driver,'accept_offer')
        qr=app.request(self.store_user,'/api/store/orders')[1]['orders'][0]['pickup_qr']
        route='/api/order/action'
        photo='data:image/png;base64,iVBORw0KGgo='
        app.post(app.driver,route,dict(id=app.oid,action='store_qr_pickup',qr=qr,pickup_photo=photo))
        order=app.request(app.driver,'/api/state')[1]['orders'][0]
        self.assertTrue(order['can_return_to_store'])
        failure=dict(id=app.oid,action='delivery_failed',reason='رفض العميل',return_to_store=True)
        with patch.dict('os.environ', {'WALLAHA_CASH_STORE_RETURNS':''}):
            self.assertFalse(app.request(app.driver,'/api/state')[1]['orders'][0]['can_return_to_store'])
            self.assertEqual(app.request(app.driver,route,failure)[0],400)
            self.assertEqual(app.request(app.driver,'/api/state')[1]['orders'][0]['status'],'on_way')
        self.assertEqual(app.request(app.customer,route,failure)[0],403)
        app.post(app.driver,route,failure)
        app.post(app.driver,route,failure)
        self.assertEqual(app.request(self.store_user,'/api/store/orders')[1]['orders'][0]['status'],'returning')
        proof=dict(id=app.oid,action='returned',return_photo=photo)
        self.assertEqual(app.request(app.driver,route,proof)[0],400)
        proof['return_photo']='data:image/png;base64,iVBORw0KGgoA'
        self.assertEqual(app.request(app.driver,route,dict(proof,cash_collected=True))[0],400)
        for _ in range(2):
            app.post(app.driver,route,proof)
        with server.connect() as db:
            row=db.execute('SELECT status,return_fee,cash_collected,total FROM orders WHERE id=?',(app.oid,)).fetchone()
            self.assertEqual(tuple(row),('returned',0,0,order['total']))
            self.assertEqual(server.driver_wallet(db,app.did)['cash_due'],0)
            self.assertEqual(server.store_wallet(db,self.store)['pending_cents'],0)
            self.assertEqual(db.execute("SELECT COUNT(*) FROM events WHERE order_id=? AND action LIKE 'تم الإرجاع للمحل%'",(app.oid,)).fetchone()[0],1)

    def test_store_wallet_follows_pickup_and_delivery_once(self):
        app = self.app
        route = '/api/store/orders'
        with server.connect() as db:
            db.execute('UPDATE orders SET total=60,delivery_fee=20 WHERE id=?', (app.oid,))
            db.execute("""INSERT INTO order_items(order_id,name,quantity,unit_price)
                VALUES (?, 'Wallet item',2,25)""", (app.oid,))
        self.assertEqual(app.request(self.store_user, route)[1]['wallet'],
                         {'balance_cents': 0, 'pending_cents': 0})
        app.post(self.store_user, '/api/store/ready', {'id': app.oid})
        app.action(app.driver, 'accept_offer')
        qr = app.request(self.store_user, route)[1]['orders'][0]['pickup_qr']
        photo = 'data:image/png;base64,iVBORw0KGgo='
        scan = {'id': app.oid, 'action': 'store_qr_pickup', 'qr': qr, 'pickup_photo': photo}
        for _ in range(2):
            app.post(app.driver, '/api/order/action', scan)
        data = app.request(self.store_user, route)[1]
        self.assertEqual(data['wallet'], {'balance_cents': 0, 'pending_cents': 5000})
        picked_up_at = data['orders'][0]['picked_up_at']
        self.assertTrue(picked_up_at)
        self.assertIsNone(data['orders'][0]['delivered_at'])
        delivery = {'id': app.oid, 'action': 'delivered', 'delivery_photo': photo, 'cash_collected': True}
        app.post(app.driver, '/api/order/action', delivery)
        self.assertEqual(app.request(app.customer, '/api/order/action', delivery)[0], 403)
        self.assertEqual(app.post(app.driver, '/api/order/action', delivery), {'ok':True})
        with server.connect() as db:
            self.assertEqual(len(server.driver_wallet(db,app.did)['entries']),1)
            driver_stats=next(row for row in server.admin_daily_stats(db)['drivers'] if row['id']==app.did)
            self.assertEqual((driver_stats['delivered_today'],driver_stats['amount_today']),(1,60))
            self.assertEqual(db.execute("SELECT COUNT(*) FROM events WHERE order_id=? AND action='تم التسليم وأرفق الطيار صورة المكان'",(app.oid,)).fetchone()[0],1)
        data = app.request(self.store_user, route)[1]
        self.assertEqual(data['wallet'], {'balance_cents': 5000, 'pending_cents': 0})
        order = data['orders'][0]
        self.assertEqual(order['status'], 'delivered')
        self.assertEqual(order['driver_name'], 'Test Driver')
        self.assertEqual(order['picked_up_at'], picked_up_at)
        self.assertTrue(order['delivered_at'])
        self.assertNotIn('delivery_fee', order)
        self.assertNotIn('total', order)
        self.assertEqual(order['items'][0]['image'], '')
        self.assertNotIn('pickup_qr', order)
        other = app.request(self.other_user, route)[1]
        self.assertEqual(other['orders'], [])
        self.assertEqual(other['wallet'], {'balance_cents': 0, 'pending_cents': 0})

    def test_store_catalog_sync_and_customer_checkout(self):
        app = self.app
        catalog = '/api/store/products'
        with server.connect() as db:
            db.execute("DELETE FROM settings WHERE key='delivery_extra_rate'")
            before = db.execute('SELECT version FROM customer_live_state WHERE id=1').fetchone()[0]
        image = 'data:image/jpeg;base64,/9j/'
        app.post(self.store_user, catalog, {'action': 'add', 'name': 'Test Juice', 'price': '21.50',
                                           'stock': '10', 'image': image})
        item = app.request(self.store_user, catalog)[1]['items'][0]
        pid = item['id']
        self.assertEqual(app.request(self.other_user, catalog)[1]['items'], [])
        self.assertEqual(app.request(self.other_user, catalog, {'action': 'hide', 'id': pid})[0], 404)
        delta = app.request(app.customer, f'/api/customer-sync?since={before}')[1]
        self.assertIn(pid, [p['id'] for p in delta['products']])
        admin = app.request(app.owner, '/api/state')[1]
        self.assertIn(pid, [p['id'] for p in admin['products']])
        created = app.post(app.customer, '/api/order', {
            'kind': 'products', 'payment': 'cash', 'area': server.AREAS[0],
            'address': 'Test delivery address', 'latitude': 29.86, 'longitude': 31.27,
            'merchant_id': self.store, 'client_request_id': 'test-store-order',
            'items': [{'product_id': pid, 'quantity': 2}],
        })
        oid = created['id']
        for user in (app.customer, app.owner):
            order = next(o for o in app.request(user, '/api/state')[1]['orders'] if o['id'] == oid)
            self.assertTrue(order['store_preparing'])
        order = next(o for o in app.request(self.store_user, '/api/store/orders')[1]['orders'] if o['id'] == oid)
        self.assertEqual(order['items'][0]['name'], 'Test Juice')
        self.assertEqual(order['items'][0]['image'], image)
        edit = {'action': 'edit', 'id': pid, 'name': 'Orange Juice', 'price': '25.75', 'stock': '9'}
        self.assertEqual(app.request(self.other_user, catalog, edit)[0], 404)
        self.assertEqual(app.request(self.store_user, catalog, dict(edit, stock='-1'))[0], 400)
        app.post(self.store_user, catalog, edit)
        edited = next(p for p in app.request(app.customer, '/api/catalog')[1]['products'] if p['id'] == pid)
        self.assertEqual((edited['name'], edited['price'], edited['stock']), ('Orange Juice', 25.75, 9))
        for action in ('hide', 'publish', 'archive'):
            app.post(self.store_user, catalog, {'action': action, 'id': pid})
            visible = [p['id'] for p in app.request(app.customer, '/api/catalog')[1]['products']]
            self.assertEqual(pid in visible, action == 'publish')
        self.assertEqual(app.request(self.store_user, catalog)[1]['items'], [])
        order = next(o for o in app.request(app.owner, '/api/state')[1]['orders'] if o['id'] == oid)
        self.assertEqual(order['items'][0]['name'], 'Test Juice')

    def test_weight_minimum_is_not_a_step(self):
        app = self.app
        path = '/api/store/products'
        data = dict(action='add', name='Loose fruit', stock=5, price=100,
                    sale_step_grams=1, min_weight_grams=150)
        for invalid in (-1, 0.5, True):
            self.assertEqual(app.request(self.store_user, path, dict(data, min_weight_grams=invalid))[0], 400)
        app.post(self.store_user, path, data)
        item = app.request(self.store_user, path)[1]['items'][0]
        self.assertEqual(item['min_weight_grams'], 150)
        pid = item['id']
        product = next(p for p in app.request(app.customer, '/api/catalog')[1]['products'] if p['id']==pid)
        self.assertEqual(product['min_weight_grams'], 150)
        for grams in (150, 151, 200, 250, 350, 500):
            self.assertEqual(server.order_quantity(product, grams/1000), grams/1000)
        with server.connect() as db:
            db.execute("DELETE FROM settings WHERE key='delivery_extra_rate'")
        payload = dict(kind='products', payment='cash', area=server.AREAS[0], address='Test delivery address',
                       latitude=29.86, longitude=31.27, merchant_id=self.store, client_request_id='min-weight-order')
        for grams in (50, 100, 149):
            payload['items'] = [dict(product_id=pid, quantity=grams/1000)]
            status, result = app.request(app.customer, '/api/order', payload)
            self.assertEqual(status, 400)
            self.assertIn('150', result['error'])
        app.post(self.store_user, path, dict(data, action='edit', id=pid, min_weight_grams=120))
        payload['items'] = [dict(product_id=pid, quantity=.12)]
        app.post(app.customer, '/api/order', dict(payload, expected_subtotal_cents=1200))
        app.post(self.store_user, path, dict(data, action='edit', id=pid, min_weight_grams=0))
        self.assertEqual(app.request(self.store_user, path)[1]['items'][0]['min_weight_grams'], 0)

    def test_merchant_sells_by_weight_from_catalog_to_cancellation(self):
        app = self.app
        catalog = '/api/store/products'
        product = {'action': 'add', 'name': 'Loose produce 500 g', 'price': '199.99',
                   'stock': '1.125', 'sale_step_grams': 125}
        self.assertEqual(app.request(self.store_user,catalog,dict(product,stock='1.0001'))[0],400)
        self.assertEqual(app.request(self.store_user,catalog,dict(product,sale_step_grams=-1))[0],400)
        app.post(self.store_user,catalog,product)
        merchant_product = app.request(self.store_user,catalog)[1]['items'][0]
        pid = merchant_product['id']
        self.assertTrue(merchant_product['sold_by_weight'])
        self.assertEqual(merchant_product['sale_step_grams'],125)
        app.post(self.store_user,catalog,dict(product,action='edit',id=pid))
        customer_product = next(p for p in app.request(app.customer,'/api/catalog')[1]['products'] if p['id']==pid)
        self.assertEqual((customer_product['sale_step_grams'],customer_product['stock']),(125,1.125))
        self.assertEqual(server.weight_basis(customer_product),1)
        self.assertFalse(server.sold_by_weight({'name':'تفاح','category':'خضار','sale_step_grams':0}))
        with server.connect() as db:
            db.execute("DELETE FROM settings WHERE key='delivery_extra_rate'")
        payload = {'kind':'products','payment':'cash','area':server.AREAS[0],
                   'address':'Test delivery address','latitude':29.86,'longitude':31.27,
                   'merchant_id':self.store,'client_request_id':'weighted-product'}
        for quantity in (.1,1.25):
            status, _ = app.request(app.customer,'/api/order',
                                    dict(payload,items=[{'product_id':pid,'quantity':quantity}]))
            self.assertEqual(status,400)
        result = app.post(app.customer,'/api/order',dict(payload,expected_subtotal_cents=2500,
                          items=[{'product_id':pid,'quantity':.125}]))
        order = next(o for o in app.request(self.store_user,'/api/store/orders')[1]['orders'] if o['id']==result['id'])
        self.assertEqual(order['products_cents'],2500)
        self.assertEqual((order['items'][0]['quantity'],order['items'][0]['unit'],order['items'][0]['line_cents']),
                         (.125,'كجم',2500))
        merchant_product = app.request(self.store_user,catalog)[1]['items'][0]
        self.assertEqual(merchant_product['stock'],1)
        self.assertEqual(app.request(self.store_user,catalog,dict(product,action='edit',id=pid,
                         sale_step_grams=0,stock='2'))[0],400)
        app.post(app.customer,'/api/order/action',{'id':result['id'],'action':'customer_cancel'})
        self.assertEqual(app.request(self.store_user,catalog)[1]['items'][0]['stock'],1.125)

    def test_daily_merchant_hours_block_orders_at_closing_time(self):
        app = self.app
        route = '/api/merchant/update'
        hours = {'id': self.store, 'area': server.AREAS[0], 'opens_at': '22:00', 'closes_at': '02:00'}
        self.assertEqual(app.request(app.owner, route, dict(hours, closes_at=''))[0], 400)
        app.post(app.owner, route, hours)
        shop = next(m for m in app.request(app.customer, '/api/catalog')[1]['merchants'] if m['id'] == self.store)
        self.assertEqual((shop['opens_at'], shop['closes_at']), ('22:00', '02:00'))
        app.post(self.store_user, '/api/store/products', {'action': 'add', 'name': 'Juice', 'price': 20, 'stock': 5})
        product = app.request(self.store_user, '/api/store/products')[1]['items'][0]
        with server.connect() as db:
            db.execute("DELETE FROM settings WHERE key='delivery_extra_rate'")
        order = {
            'kind': 'products', 'payment': 'cash', 'area': server.AREAS[0],
            'address': 'Test delivery address', 'latitude': 29.86, 'longitude': 31.27,
            'merchant_id': self.store, 'client_request_id': 'merchant-hours',
            'items': [{'product_id': product['id'], 'quantity': 1}],
        }
        clock = server.datetime
        with patch.object(server, 'datetime', wraps=clock) as mocked:
            mocked.now.return_value = clock(2026, 12, 6, 2, 0, tzinfo=server.CAIRO)
            status, error = app.request(app.customer, '/api/order', order)
            self.assertEqual(status, 400)
            self.assertIn('مغلق', error['error'])
            mocked.now.return_value = clock(2026, 12, 6, 22, 0, tzinfo=server.CAIRO)
            self.assertTrue(app.post(app.customer, '/api/order', order)['id'])

    def test_owner_creates_shop_and_login_atomically(self):
        app = self.app
        route = '/api/merchant/create'
        details = {
            'name': 'New Restaurant', 'category': 'مطاعم', 'area': server.AREAS[0],
            'address': 'New pickup point', 'lat': 29.85, 'lon': 31.27,
            'store_username': 'newrestaurant', 'store_password': 'test-password-only',
            'opens_at': '09:00', 'closes_at': '21:00',
        }
        self.assertEqual(app.request(app.customer, route, details)[0], 403)
        result = app.post(app.owner, route, details)
        self.assertEqual(result['store_username'], 'newrestaurant')
        shop = next(m for m in app.request(app.owner, '/api/state')[1]['merchants'] if m['id'] == result['id'])
        self.assertEqual((shop['opens_at'], shop['closes_at']), ('09:00', '21:00'))
        login = app.post(0, '/api/login', {
            'phone': 'newrestaurant', 'password': 'test-password-only', 'expected_role': 'merchant',
        })
        self.assertEqual(login['role'], 'merchant')
        self.assertEqual(app.request(login['token'], '/api/store/orders')[1]['shop'], 'New Restaurant')
        self.assertEqual(app.request(app.owner, route, dict(details, name='Duplicate Account'))[0], 400)
        self.assertEqual(app.request(app.owner, route, dict(details, name='Missing Password', store_password=''))[0], 400)
        with server.connect() as db:
            names = {row['name'] for row in db.execute("SELECT name FROM merchants WHERE name IN ('Duplicate Account','Missing Password')")}
            self.assertFalse(names)
