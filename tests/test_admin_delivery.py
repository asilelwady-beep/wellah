import unittest
from unittest.mock import patch

import server
import test_trip_proximity as fixtures


class AdminDeliveryTests(unittest.TestCase):
    def setUp(self):
        app = self.app = fixtures.TripProximityTests()
        self.addCleanup(app.doCleanups)
        app.setUp()
        self.path = '/api/order/action'
        self.data = dict(id=app.oid,action='admin_deliver',driver_id=app.did,total=70,
                         payment='cash',confirmed=True,cash_collected=True)
        self.driver_data = dict(id=app.oid,action='delivered',cash_collected=True,
                                delivery_photo='data:image/jpeg;base64,/9j/')
        with server.connect() as db:
            db.execute("UPDATE orders SET total=70,delivery_fee=30,status='on_way' WHERE id=?",(app.oid,))

    def order(self):
        with server.connect() as db:
            return db.execute('SELECT * FROM orders WHERE id=?',(self.app.oid,)).fetchone()

    def test_cash_retries_and_late_photo(self):
        a=self.app
        with patch.object(server,'release_wallet_offers',wraps=server.release_wallet_offers) as release:
            a.post(a.owner,self.path,self.data)
            row=self.order()
            self.assertEqual(row['status'],'delivered')
            self.assertEqual(row['delivery_admin_id'],a.owner)
            self.assertTrue(row['commission_locked'])
            self.assertTrue(row['cash_collected'])
            self.assertFalse(row['cash_settled'])
            self.assertFalse(row['delivery_photo'])
            a.post(a.owner,self.path,self.data)
            a.post(a.driver,self.path,self.driver_data)
            a.post(a.driver,self.path,self.driver_data)
            release.assert_called_once()
        self.assertEqual(self.order()['delivery_photo'],self.driver_data['delivery_photo'])
        with server.connect() as db:
            events=db.execute('SELECT action FROM events WHERE order_id=?',(a.oid,)).fetchall()
            self.assertEqual(len(events),2)
            self.assertEqual(server.admin_daily_stats(db)['drivers'][0]['delivered_today'],1)

    def test_permissions_stale_details_and_cash(self):
        a=self.app
        for uid in (a.customer,a.driver):
            self.assertEqual(a.request(uid,self.path,self.data)[0],403)
        for change in (dict(total=71),dict(driver_id=0),dict(payment='wallet')):
            self.assertEqual(a.request(a.owner,self.path,dict(self.data,**change))[0],409)
        for change in (dict(cash_collected=False),dict(confirmed=False)):
            self.assertEqual(a.request(a.owner,self.path,dict(self.data,**change))[0],400)
        self.assertEqual(a.request(a.driver,self.path,dict(self.driver_data,delivery_photo=''))[0],400)
        self.assertEqual(self.order()['status'],'on_way')
        for status in ('assigned','ready','returning','cancelled','returned'):
            with server.connect() as db:
                db.execute("UPDATE orders SET status=? WHERE id=?",(status,a.oid))
            self.assertEqual(a.request(a.owner,self.path,self.data)[0],400)
            self.assertEqual(self.order()['status'],status)

    def test_driver_first(self):
        a=self.app
        a.post(a.driver,self.path,self.driver_data)
        a.post(a.owner,self.path,self.data)
        self.assertIsNone(self.order()['delivery_admin_id'])
        self.assertEqual(self.order()['delivery_photo'],self.driver_data['delivery_photo'])

    def test_wallet(self):
        a=self.app
        with server.connect() as db:
            db.execute("UPDATE orders SET payment='wallet',status='picked_up' WHERE id=?",(a.oid,))
        a.post(a.owner,self.path,dict(self.data,payment='wallet',cash_collected=False))
        self.assertEqual(self.order()['status'],'delivered')
        self.assertFalse(self.order()['cash_collected'])
