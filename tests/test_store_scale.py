import sqlite3
import time
import unittest
from unittest.mock import patch

import server


class StoreScaleTests(unittest.TestCase):
    def test_number_fallback_preserves_legacy_and_active_numbers(self):
        with sqlite3.connect(':memory:') as db:
            db.execute('CREATE TABLE orders(id INTEGER PRIMARY KEY, order_number INTEGER, status TEXT)')
            db.execute("INSERT INTO orders VALUES(1000,NULL,'new')")
            with patch.object(server.secrets, 'randbelow', return_value=0):
                self.assertNotEqual(server.new_order_number(db), 1000)
                db.executemany("INSERT INTO orders VALUES(?,?,'new')", ((i,i) for i in range(1001,10000)))
                with self.assertRaises(ValueError):
                    server.new_order_number(db)
                db.execute("UPDATE orders SET status='delivered' WHERE id=2332")
                self.assertEqual(server.new_order_number(db),2332)

    def test_measured_two_km_jump_and_valid_movement(self):
        now = time.time()
        previous = dict(lat=29.85,lon=31.26,location_at=server.now(),gps_accuracy=10,gps_measured_ms=(now-5)*1000)
        sample = dict(lat=29.868,lon=31.26,accuracy_m=8,fix_ms=now*1000)
        self.assertIsNone(server.driver_sample_quality(previous,sample,now))
        sample['lat']=29.8503
        self.assertEqual(server.driver_sample_quality(previous,sample,now),(8,now*1000))

    def test_packed_public_products_filtered_and_invalidated(self):
        with sqlite3.connect(':memory:') as db, patch.object(server,'_customer_catalog_cache',None), patch.object(server,'_packed_products_cache',None):
            db.row_factory=sqlite3.Row
            db.executescript("""CREATE TABLE admin_catalog_revision(id,revision);
                INSERT INTO admin_catalog_revision VALUES(1,'one');
                CREATE TABLE customer_live_state(id,version);
                INSERT INTO customer_live_state VALUES(1,1);""")
            def catalog(price):
                return dict(products=[dict(category='food',requires_prescription=False,price=price),
                    dict(category='other',requires_prescription=True,price=99)],draft_catalog=[])
            with patch.object(server,'load_customer_catalog',side_effect=[catalog(10),catalog(20)]) as load:
                first=server.customer_catalog_state(db,packed=True)
                self.assertEqual(first['products_packed'][1],[['food',False,10]])
                self.assertNotIn('products_packed',server.customer_catalog_state(db,'one',packed=True))
                self.assertEqual(len(server.customer_catalog_state(db)['products']),2)
                db.execute("UPDATE admin_catalog_revision SET revision='two'")
                self.assertEqual(server.customer_catalog_state(db,packed=True)['products_packed'][1],[['food',False,20]])
                self.assertEqual(load.call_count,2)

    def test_checkout_rolls_back_and_releases_connection(self):
        with patch.object(server,'DB',':memory:'), server.WallahaHTTPServer(('127.0.0.1',0),server.Handler) as http:
            with http.request_db('/api/order') as db:
                db.execute('CREATE TABLE transient(value)')
                db.execute('INSERT INTO transient VALUES(1)')
            with http.request_db('/api/store/orders') as other:
                self.assertIs(db,other)
                self.assertFalse(other.in_transaction)
                self.assertEqual(other.execute('SELECT * FROM transient').fetchone()[0],1)
            with self.assertRaises(ValueError):
                with http.request_db('/api/order') as db:
                    db.execute('INSERT INTO transient VALUES(2)')
                    raise ValueError()
            self.assertTrue(http._connections.empty())

    def test_order_writes_queue_and_release_after_error(self):
        from concurrent.futures import ThreadPoolExecutor
        from threading import Event
        started, entered = Event(), Event()
        with patch.object(server,'DB',':memory:'), server.WallahaHTTPServer(('127.0.0.1',0),server.Handler) as http:
            def next_order():
                started.set()
                with http.request_db('/api/order'):
                    entered.set()
            with ThreadPoolExecutor(1) as pool:
                with self.assertRaises(ValueError):
                    with http.request_db('/api/order'):
                        pending = pool.submit(next_order)
                        self.assertTrue(started.wait(2))
                        with http.request_db('/api/driver/offers'):
                            self.assertFalse(entered.wait(.05))
                        raise ValueError('rollback')
                pending.result(timeout=2)
                self.assertTrue(entered.is_set())
