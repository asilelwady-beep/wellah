import unittest
from unittest.mock import patch

import server
import test_store_handoff as fixtures


class LiveRateTests(unittest.TestCase):
    def setUp(self):
        f = fixtures.StoreHandoffTest()
        self.addCleanup(f.doCleanups)
        f.setUp()
        self.f = f
        self.a = f.app
        with server.connect() as db:
            db.execute('DELETE FROM orders WHERE id=?',(self.a.oid,))
            db.execute('UPDATE drivers SET area=?, vehicle_type=? WHERE id=?',
                       (server.AREAS[0],'موتوسيكل',self.a.did))
        self.path = '/api/state?customer_catalog=compact'
        self.customer = lambda: self.a.request(self.a.customer,self.path)[1]

    @patch.object(server,'road_km',return_value=4.1)
    def test_vehicle_prices_and_locked_motorbike_order(self, road):
        a=self.a
        for i,(vehicle,key) in enumerate(server.RIDE_RATE_KEYS.items()):
            order=dict(kind='ride',vehicle=vehicle,area=server.AREAS[0],address='Test destination',
                       latitude=29.81,longitude=31.25,pickup='Test pickup',destination='Test destination',
                       pickup_lat=29.85,pickup_lon=31.27,payment='cash',client_request_id=f'lab-ride-{i}')
            def rate(amount):
                a.post(a.owner,'/api/ride-rates',dict(vehicle=vehicle,base_km=3,base=amount,extra=7))
            rate(20+i)
            old=a.post(a.customer,'/api/delivery-quote',order)
            self.assertEqual(old['fee'],34+i)
            version=self.customer()['customer_live_revision']
            rate(40+i)
            self.assertTrue(a.request(a.customer,f'/api/customer-sync?since={version}')[1]['reload_state'])
            self.assertEqual(float(self.customer()['settings'][key+'_base']),40+i)
            self.assertEqual(a.request(a.customer,'/api/order',dict(order,delivery_quote=old['quote_token']))[0],400)
            new=a.post(a.customer,'/api/delivery-quote',order)
            self.assertEqual(new['fee'],54+i)
            if key=='ride_motorbike':
                ride=dict(order,delivery_quote=new['quote_token'])
                expected=new['fee']
        created=a.post(a.customer,'/api/order',ride)
        a.post(a.owner,'/api/ride-rates',dict(vehicle='موتوسيكل',base_km=2,base=80,extra=9))
        a.post(a.driver,'/api/order/action',dict(id=created['id'],action='accept_offer'))
        for uid,path in [(a.customer,self.path),(a.owner,'/api/state?admin_catalog=summary'),(a.driver,'/api/state?driver_view=active')]:
            orders=a.request(uid,path)[1]['orders']
            saved=next(o for o in orders if o['id']==created['id'])
            self.assertEqual(saved['total'],expected)

    def test_banner_publish_delete_unchanged_product_catalog(self):
        a=self.a
        with server.connect() as db:
            revision=server.banner_settings(db)['revision']
        first=self.customer()
        path=self.path+'&customer_catalog_revision='+first['customer_catalog_revision']
        offer=dict(title='عرض مؤقت',detail='خصم',visible=True)
        url='/api/admin/banner-offers'
        saved=a.post(a.owner,url,dict(offers=[offer],revision=revision))
        self.assertIn(offer['title'],[o['title'] for o in a.request(a.customer,path)[1]['banner_offers']])
        version=self.customer()['customer_live_revision']
        a.post(a.owner,url,dict(action='remove',revision=saved['revision'],index=0))
        delta=a.request(a.customer,f'/api/customer-sync?since={version}')[1]
        self.assertTrue(delta['changed'])
        self.assertNotIn(offer['title'],[o['title'] for o in delta['banner_offers']])
        self.assertNotIn(offer['title'],[o['title'] for o in a.request(a.customer,path)[1]['banner_offers']])

    @patch.object(server,'road_km',return_value=2)
    def test_admin_price_store_offer_and_discount_across_roles(self,road):
        a,f=self.a,self.f
        with server.connect() as db:
            pid=db.execute("""INSERT INTO products(name,category,price,stock,active,merchant_id)
                VALUES('Product','سوبر ماركت',100,10,1,?)""",(f.store,)).lastrowid
        a.post(a.owner,'/api/delivery-rate',dict(base_km=3,base_fee=30,extra_rate=5))
        a.post(f.store_user,'/api/store/offers',dict(action='save',product_id=pid,title='عرض المتجر'))
        menu='/api/store/products'
        before=a.request(f.store_user,menu)[1]['revision']
        version=self.customer()['customer_live_revision']
        a.post(a.owner,'/api/product/update',dict(id=pid,merchant_id=f.store,price=80,stock=10,active=True))
        changed=a.request(a.customer,f'/api/customer-sync?since={version}')[1]
        self.assertEqual(changed['products'][0]['price'],80)
        self.assertEqual(a.request(f.store_user,menu+'?revision='+before)[1]['items'][0]['price'],80)
        self.assertEqual(a.request(f.store_user,'/api/store/offers')[1]['items'][0]['price'],80)
        a.post(f.store_user,'/api/store/discounts',dict(product_ids=[pid],percent=10))
        customer=self.customer()
        self.assertEqual(next(p['price'] for p in customer['products'] if p['id']==pid),72)
        self.assertIn('عرض المتجر',[o['title'] for o in customer['banner_offers']])
        order=dict(kind='products',merchant_id=f.store,payment='cash',area=server.AREAS[0],
                   items=[dict(product_id=pid,quantity=1)],address='Test customer',latitude=29.86,
                   longitude=31.28,client_request_id='discount-flow')
        order['delivery_quote']=a.post(a.customer,'/api/delivery-quote',order)['quote_token']
        self.assertEqual(a.request(a.customer,'/api/order',dict(order,expected_subtotal_cents=8000))[0],409)
        oid=a.post(a.customer,'/api/order',dict(order,expected_subtotal_cents=7200))['id']
        a.post(f.store_user,'/api/store/ready',dict(id=oid))
        a.post(a.driver,'/api/order/action',dict(id=oid,action='accept_offer'))
        a.post(f.store_user,'/api/store/offers',dict(action='remove',product_id=pid))
        self.assertNotIn('عرض المتجر',[o['title'] for o in self.customer()['banner_offers']])
        for uid,path in [(a.customer,self.path),(a.owner,'/api/state?admin_catalog=summary'),
                         (a.driver,'/api/state'),(f.store_user,'/api/store/orders?view=current')]:
            result=a.request(uid,path)[1]
            row=next(r for r in result['orders'] if r['id']==oid)
            if uid==f.store_user:
                self.assertEqual(row['products_cents'],7200)
            else:
                self.assertEqual(row['total'],102)
