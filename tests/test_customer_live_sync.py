import unittest
import server
import test_trip_proximity as fixtures

class CustomerLiveSyncTests(unittest.TestCase):
    def setUp(self):
        self.app=fixtures.TripProximityTests();self.app.setUp();self.addCleanup(self.app.doCleanups)
        with server.connect() as db:
            self.mid=db.execute("INSERT INTO merchants(name,category,area,address,lat,lon) VALUES('Live Store','سوبر ماركت','A','Street',30,31)").lastrowid
            self.pid=db.execute("INSERT INTO products(name,category,price,stock,active,merchant_id,catalog_preview) VALUES('Live Product','سوبر ماركت',20,10,1,?,1)",(self.mid,)).lastrowid
    def test_incremental_stock_preserves_previous_responses_and_rechecks_visibility(self):
        import gzip
        import json
        from unittest.mock import patch

        def stock(data):
            fields, products = data['products_packed']
            return next((row[fields.index('stock')] for row in products
                         if row[fields.index('id')] == self.pid), None)

        with server.connect() as db:
            first = server.customer_catalog_state(db, packed=True)
            self.assertEqual(stock(first), 10)
            server.gzip_catalog_response(first)
            db.execute('UPDATE products SET stock=9 WHERE id=?', (self.pid,))
            with patch.object(server, 'load_customer_catalog', side_effect=AssertionError('full reload')):
                second = server.customer_catalog_state(db, packed=True)
                self.assertEqual(stock(second), 9)
                self.assertEqual(stock(first), 10)
                self.assertEqual(stock(json.loads(gzip.decompress(server.gzip_catalog_response(second)))), 9)
                full = server.customer_catalog_state(db)
                self.assertEqual(next(p['stock'] for p in full['products'] if p['id']==self.pid), 9)
            db.execute('UPDATE products SET stock=0 WHERE id=?', (self.pid,))
            self.assertIsNone(stock(server.customer_catalog_state(db, packed=True)))
            db.execute('UPDATE products SET stock=7,price=31 WHERE id=?', (self.pid,))
            self.assertEqual(stock(server.customer_catalog_state(db, packed=True)), 7)
            db.execute('UPDATE merchants SET active=0 WHERE id=?', (self.mid,))
            db.execute('UPDATE products SET stock=6 WHERE id=?', (self.pid,))
            self.assertIsNone(stock(server.customer_catalog_state(db, packed=True)))

    def get(self,path):
        code,data=self.app.request(self.app.customer,path);self.assertEqual(code,200);return data
    def test_saved_price_and_banner_arrive_as_small_delta(self):
        initial=self.get('/api/catalog?customer_catalog=compact')
        self.assertIn('customer_live_revision',list(initial))
        version=initial['customer_live_revision']
        code,saved=self.app.request(self.app.owner,'/api/product/update',{'id':self.pid,'price':23,'stock':10,'active':True,'merchant_id':self.mid})
        self.assertEqual(code,200,saved)
        delta=self.get('/api/customer-sync?since='+str(version))
        self.assertFalse(delta['reload_state']);self.assertTrue(delta['changed'])
        self.assertEqual(delta['changed_product_ids'],[self.pid])
        self.assertEqual(delta['products'][0]['price'],23)
        self.assertEqual(len(delta['draft_catalog']),1)
        self.assertNotIn('user',delta);self.assertNotIn('orders',delta)
        version=delta['customer_live_revision']
        quiet=self.get('/api/customer-sync?since='+str(version))
        self.assertFalse(quiet['changed']);self.assertNotIn('products',quiet)
        code,_=self.app.request(self.app.owner,'/api/admin/banner-offers',{'revision':0,'offers':[{'title':'New Live Offer','detail':'','visible':True}]})
        self.assertEqual(code,200)
        offer=self.get('/api/customer-sync?since='+str(version))
        self.assertEqual(offer['banner_offers'][0]['title'],'New Live Offer')
        self.assertEqual(offer['changed_product_ids'],[]);self.assertFalse(offer['reload_state'])
        version=offer['customer_live_revision']
        with server.connect() as db:db.execute('UPDATE products SET deleted=1,active=0,catalog_preview=0 WHERE id=?',(self.pid,))
        removed=self.get('/api/customer-sync?since='+str(version))
        self.assertEqual(removed['changed_product_ids'],[self.pid]);self.assertEqual(removed['products'],[]);self.assertEqual(removed['draft_catalog'],[])
    def test_private_order_and_discount_changes_do_not_invalidate_public_catalog(self):
        state=self.get('/api/state?customer_catalog=compact')
        url='/api/customer-sync?since='+str(state['customer_live_revision'])
        revision=state['customer_account_revision']
        with server.connect() as db:
            db.execute("UPDATE users SET shipping_discount_cents=600 WHERE id=?",(self.app.customer,))
            server.log(db,self.app.oid,'حالة الطلب تغيّرت')
        delta=self.get(url)
        self.assertFalse(delta['changed'])
        self.assertGreater(delta['customer_account_revision'],revision)
        self.assertNotIn('customer_account_revision',self.app.request(0,url)[1])
        self.assertEqual(self.app.request(self.app.owner,url)[0],401)

    def test_metadata_changes_require_refresh_and_rollback_is_not_published(self):
        initial=self.get('/api/state?customer_catalog=compact');version=initial['customer_live_revision']
        with server.connect() as db:
            db.execute('UPDATE products SET price=999 WHERE id=?',(self.pid,));db.rollback()
        self.assertFalse(self.get('/api/customer-sync?since='+str(version))['changed'])
        with server.connect() as db:db.execute('UPDATE merchants SET active=0 WHERE id=?',(self.mid,))
        self.assertTrue(self.get('/api/customer-sync?since='+str(version))['reload_state'])
        self.assertTrue(self.get('/api/customer-sync?since=999999999')['reload_state'])

    def test_owner_can_manage_store_groups_and_customers_receive_changes(self):
        path = '/api/admin/store-groups'
        catalog = '/api/catalog?customer_catalog=compact'
        initial = self.get(catalog)
        group = {'name': 'الحلويات', 'active': True, 'merchant_ids': [self.mid]}
        self.assertEqual(self.app.request(self.app.customer, path, group)[0], 403)
        saved = self.app.post(self.app.owner, path, group)['store_groups'][0]
        self.assertTrue(self.get('/api/customer-sync?since='+str(initial['customer_live_revision']))['reload_state'])
        self.assertEqual(self.get(catalog)['store_groups'], [saved])
        self.assertEqual(self.get('/api/state?customer_catalog=compact')['store_groups'], [saved])
        self.assertEqual(self.app.request(self.app.owner, path, {**group, 'id': saved['id'], 'merchant_ids': [123456]})[0], 400)
        self.assertEqual(self.get(catalog)['store_groups'], [saved])
        self.app.post(self.app.owner, path, {**group, 'id': saved['id'], 'active': False})
        self.assertEqual(self.get(catalog)['store_groups'], [])
        self.app.post(self.app.owner, path, {**group, 'id': saved['id'], 'name': 'المأكولات'})
        self.assertEqual(self.get(catalog)['store_groups'][0]['name'], 'المأكولات')
        with server.connect() as db:
            db.execute('UPDATE merchants SET active=0 WHERE id=?', (self.mid,))
        self.assertEqual(self.get(catalog)['store_groups'][0]['merchant_ids'], [])
        self.app.post(self.app.owner, path, {'id': saved['id'], 'action': 'delete'})
        self.assertEqual(self.get(catalog)['store_groups'], [])
        with server.connect() as db:
            self.assertIsNotNone(db.execute('SELECT id FROM merchants WHERE id=?', (self.mid,)).fetchone())



    def test_empty_group_logo_and_edits(self):
        path = '/api/admin/store-groups'
        catalog = '/api/catalog?customer_catalog=compact&catalog_format=rows'
        group = dict(name='مأكولات', active=True, merchant_ids=[])
        saved = self.app.post(self.app.owner, path, dict(group, logo='data:image/jpeg;base64,/9j/2Q=='))['store_groups'][0]
        self.assertTrue(saved['logo'].startswith('/banner-image/'))
        self.assertEqual(self.get(catalog)['store_groups'], [saved])
        group.update(id=saved['id'], merchant_ids=[self.mid])
        self.app.post(self.app.owner, path, group)
        self.assertEqual(self.get(catalog)['store_groups'], [dict(saved, merchant_ids=[self.mid])])
        self.assertEqual(self.app.request(self.app.owner, path, dict(group, logo='invalid'))[0], 400)
        self.assertEqual(self.get(catalog)['store_groups'][0]['logo'], saved['logo'])
        self.app.post(self.app.owner, path, dict(group, logo=''))
        self.assertEqual(self.get(catalog)['store_groups'][0]['logo'], '')

if __name__=='__main__':unittest.main()
