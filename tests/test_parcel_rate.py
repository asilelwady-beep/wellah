import unittest
from unittest.mock import patch

import server
import test_trip_proximity as fixtures


class ParcelRateTests(unittest.TestCase):
    def test_independent_rates_and_confirmed_fee(self):
        app = fixtures.TripProximityTests()
        self.addCleanup(app.doCleanups)
        app.setUp()
        order = dict(kind='delivery', area=server.AREAS[0], payment='cash',
                     pickup='Test pickup', address='Test destination', destination='Test destination',
                     pickup_lat=29.85, pickup_lon=31.27, latitude=29.81, longitude=31.25,
                     shipment_type='ملابس', sender_name='Sender', sender_phone='01000000002',
                     recipient_name='Recipient', recipient_phone='01000000003',
                     client_request_id='parcel-independent')
        with server.connect() as db:
            db.execute('DELETE FROM orders WHERE id=?',(app.oid,))
        store = dict(base_km=3,base_fee=30,extra_rate=5)
        parcel = dict(base_km=2,base_fee=40,extra_rate=7)
        app.post(app.owner,'/api/delivery-rate',store)
        with patch.object(server,'road_km',return_value=3.1):
            def quote():
                return app.post(app.customer,'/api/delivery-quote',order)
            old = quote()
            self.assertEqual(old['fee'],35)
            self.assertEqual(app.request(app.customer,'/api/parcel-rate',parcel)[0],403)
            self.assertEqual(app.request(app.owner,'/api/parcel-rate',dict(parcel,extra_rate=-1))[0],400)
            app.post(app.owner,'/api/parcel-rate',parcel)
            with server.connect() as db:
                self.assertEqual(server.delivery_rate(db,'products',''),(3,30,5))
            self.assertEqual(app.request(app.customer,'/api/order',dict(order,delivery_quote=old['quote_token']))[0],400)
            current = quote()
            self.assertEqual(current['fee'],54)
            app.post(app.owner,'/api/delivery-rate',dict(store,base_fee='',extra_rate=''))
            created = app.post(app.customer,'/api/order',dict(order,delivery_quote=current['quote_token']))
            app.post(app.owner,'/api/parcel-rate',dict(parcel,base_fee=60))
            with server.connect() as db:
                row=db.execute('SELECT km_base_fee,km_rate,total FROM orders WHERE id=?',(created['id'],)).fetchone()
                self.assertEqual(tuple(row),(40,7,54))
