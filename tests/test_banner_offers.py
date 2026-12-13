import unittest
import base64
from pathlib import Path
import test_trip_proximity as fixtures

class BannerOfferTests(unittest.TestCase):
    def setUp(self):
        self.app = fixtures.TripProximityTests()
        self.app.setUp()
        self.addCleanup(self.app.doCleanups)
        self.offers = [
            {'title': title, 'detail': 'تفاصيل العرض', 'visible': title != 'مخفي'}
            for title in ('عرض أول', 'مخفي', 'عرض ثان', 'عرض ثالث', 'عرض رابع')
        ]

    def state(self, uid, path):
        code, value = self.app.request(uid, path)
        self.assertEqual(code, 200, value)
        return value

    def publish(self, uid, revision, items):
        return self.app.request(uid, '/api/admin/banner-offers', {'revision': revision, 'offers': items})

    def test_publish_order_visibility_retry_and_clear(self):
        self.assertEqual(self.state(self.app.customer, '/api/catalog')['banner_offers'], [])
        code, saved = self.publish(self.app.owner, 0, self.offers)
        self.assertEqual(code, 200, saved)
        self.assertEqual(self.publish(self.app.owner, 0, self.offers), [code, saved])
        expected = [o['title'] for o in self.offers if o['visible']]
        for path in ['/api/catalog', '/api/state']:
            actual = self.state(self.app.customer, path)['banner_offers']
            self.assertEqual([o['title'] for o in actual], expected)
        admin = self.state(self.app.owner, '/api/state?admin_catalog=summary')['banner_editor']
        self.assertEqual(admin, saved)
        self.assertEqual(admin['offers'], self.offers)
        self.assertEqual(self.publish(self.app.owner, saved['revision'], self.offers[::-1])[0], 200)
        self.assertEqual(self.publish(self.app.owner, saved['revision'], [])[0], 409)
        code, newest = self.publish(self.app.owner, saved['revision']+1, [])
        self.assertEqual(code, 200, newest)
        self.assertEqual(self.state(self.app.customer, '/api/catalog')['banner_offers'], [])

    def test_validation_and_access(self):
        for uid in [self.app.customer, self.app.driver]:
            self.assertEqual(self.publish(uid, 0, self.offers)[0], 403)
        bad = {**self.offers[0], 'title': '  '}
        self.assertEqual(self.publish(self.app.owner, 0, [bad])[0], 400)
        self.assertEqual(self.state(self.app.customer, '/api/catalog')['banner_offers'], [])

    def test_remove_published_offer_updates_open_customers_and_rejects_stale_retries(self):
        code, saved = self.publish(self.app.owner, 0, self.offers)
        self.assertEqual(code, 200, saved)
        catalog = self.state(self.app.customer, '/api/catalog?customer_catalog=compact')
        path = '/api/admin/banner-offers'
        removal = {'action': 'remove', 'revision': saved['revision'], 'index': 0}
        self.assertEqual(self.app.request(self.app.customer, path, removal)[0], 403)
        code, updated = self.app.request(self.app.owner, path, removal)
        self.assertEqual(code, 200, updated)
        self.assertEqual(updated['offers'], self.offers[1:])
        self.assertEqual(self.app.request(self.app.owner, path, removal)[0], 409)
        sync_path = '/api/customer-sync?since=' + str(catalog['customer_live_revision'])
        expected = [offer['title'] for offer in self.offers[1:] if offer['visible']]
        for endpoint in (sync_path, '/api/catalog', '/api/state'):
            visible = self.state(self.app.customer, endpoint)['banner_offers']
            self.assertEqual([offer['title'] for offer in visible], expected)

    def test_upload_and_publish_image(self):
        raw=(Path(__file__).resolve().parents[1]/'banner-art/care.jpg').read_bytes()
        image='data:image/jpeg;base64,'+base64.b64encode(raw).decode()
        def upload(uid, value):
            return self.app.request(uid,'/api/admin/banner-image',{'image':value})
        self.assertEqual(upload(self.app.customer,image)[0],403)
        self.assertEqual(upload(self.app.owner,'bad')[0],400)
        code, saved=upload(self.app.owner,image)
        self.assertEqual(code,200,saved)
        self.offers[0]['image']=saved['image']
        self.assertEqual(self.publish(self.app.owner,0,self.offers)[0],200)
        for path in ['/api/catalog','/api/state']:
            self.assertEqual(self.state(self.app.customer,path)['banner_offers'][0]['image'], saved['image'])
        self.offers[0]['image']='https://external.invalid/image'
        self.assertEqual(self.publish(self.app.owner,1,self.offers)[0],400)
        del self.offers[0]['image']
        self.assertEqual(self.publish(self.app.owner,1,self.offers)[0],200)
        self.assertFalse(self.state(self.app.customer,'/api/catalog')['banner_offers'][0].get('image'))

    def test_existing_trial_artwork_is_migrated_only_once(self):
        import server
        current=[{'title':'عرض الصيدلية بـ٥٩ جنيه','detail':'عرض تجريبي · عناية','visible':True},self.offers[0]]
        code,saved=self.publish(self.app.owner,0,current)
        self.assertEqual(code,200,saved)
        with server.connect() as db:
            db.execute('DROP TABLE banner_images')
            server.init_banner_images(db)
            updated=server.banner_settings(db)
            self.assertEqual(updated['revision'],2)
            self.assertTrue(updated['offers'][0]['image'].endswith('.jpg'))
            self.assertNotIn('image',updated['offers'][1])
        self.assertEqual(self.publish(self.app.owner,2,current)[0],200)
        with server.connect() as db:
            server.init_banner_images(db)
            self.assertEqual(server.banner_settings(db)['offers'],current)

    def test_purchase_link_uses_live_store_and_stock(self):
        import server
        with server.connect() as db:
            mid=db.execute("INSERT INTO merchants(name,category,area,address,lat,lon) VALUES('Test Store','سوبر ماركت','A','Street',30,31)").lastrowid
            pid=db.execute("INSERT INTO products(name,category,price,stock,merchant_id) VALUES('Test bundle','سوبر ماركت',20,5,?)",(mid,)).lastrowid
        offer={**self.offers[0],'merchant_id':mid,'product_id':pid}
        code,saved=self.publish(self.app.owner,0,[offer])
        self.assertEqual(code,200,saved)
        shown=self.state(self.app.customer,'/api/catalog')['banner_offers'][0]['purchase']
        self.assertEqual(shown['merchant_name'],'Test Store')
        self.assertEqual(shown['product_id'],pid)
        self.assertTrue(shown['available'])
        with server.connect() as db:
            db.execute('UPDATE products SET stock=0 WHERE id=?',(pid,))
        self.assertFalse(self.state(self.app.customer,'/api/catalog')['banner_offers'][0]['purchase']['available'])
        self.assertEqual(self.publish(self.app.owner,1,[{**offer,'product_id':999999999}])[0],400)
        self.assertEqual(self.publish(self.app.owner,1,[{**offer,'merchant_id':0}])[0],400)
        self.assertEqual(self.publish(self.app.owner,1,[{**offer,'product_id':True}])[0],400)

    def test_approved_existing_offers_get_real_stores_once(self):
        import server,json
        with server.connect() as db:
            db.execute("DELETE FROM catalog_imports WHERE key='owner-banner-stores-20261112-v1'")
            mids={}
            for category in ('سوبر ماركت','مستحضرات تجميل','مخبوزات وعيش'):
                mids[category]=db.execute("INSERT INTO merchants(name,category,area,address,lat,lon) VALUES('مخزن ولعه',?,'A','Street',30,31)",(category,)).lastrowid
            offers=[{'title':title,'image':image,'detail':'عرض تجريبي','visible':True} for title,image in [
                ('٢ كيلو سكر وباكو شاي بـ٩٩ جنيه','/banner-image/dac9f8a04af9fdd2bd30649c593ef219a92b2fdc43674ec4a166ce459b765cc5.jpg'),
                ('عرض الصيدلية بـ٥٩ جنيه','/banner-image/6211df7315673e2c58f527dee73f6862f4505a61cec73ba6aee9cfce74bb9502.jpg')]]
            offers.append({'title':'عرض آخر','detail':'','visible':True})
            db.execute('UPDATE banner_settings SET offers=? WHERE id=1',(json.dumps(offers),))
            server.link_approved_banner_stores(db)
            saved=server.banner_settings(db)
            self.assertEqual(saved['offers'][0]['merchant_id'],mids['سوبر ماركت'])
            self.assertEqual(saved['offers'][1]['merchant_id'],mids['مستحضرات تجميل'])
            self.assertNotIn('merchant_id',saved['offers'][2])
            self.assertNotIn('product_id',saved['offers'][0])
            shown=server.published_banner_offers(db)[0]['purchase']
            self.assertEqual(shown['merchant_name'],'مخزن ولعه');self.assertTrue(shown['store_available']);self.assertFalse(shown['available'])
            # A later dashboard edit must never be overwritten on restart.
            db.execute('UPDATE banner_settings SET offers=? WHERE id=1',(json.dumps(offers),))
            server.link_approved_banner_stores(db)
            self.assertEqual(server.banner_settings(db)['offers'],offers)
