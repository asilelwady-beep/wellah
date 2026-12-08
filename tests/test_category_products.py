import hashlib
import os
from unittest.mock import patch
import json
import tempfile
import threading
import time
import unittest
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import Request, urlopen

import server


class CategoryProductTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.previous_db = server.DB
        server.DB = Path(self.temp.name) / 'catalog.sqlite3'
        with patch.dict(os.environ, {'WALLAHA_ADMIN_PASSWORD':'catalog-local-test-password'}):
            server.init()
        with server.connect() as db:
            for uid, name, role in [(101,'Owner','admin'),(102,'Customer','customer'),(103,'Staff','admin')]:
                db.execute("INSERT INTO users(id,name,phone,role,salt,password_hash) VALUES(?,?,?,?,?,?)",
                           (uid,name,str(uid),role,'',''))
                db.execute('INSERT INTO sessions VALUES(?,?,?)',
                           (hashlib.sha256(f'catalog-token-{uid-100}'.encode()).hexdigest(),uid,int(time.time())+3600))
            db.execute('INSERT INTO staff_members VALUES(103,?,101)',('["admin-products"]',))
            db.executemany('INSERT OR REPLACE INTO categories(name,active,deleted) VALUES(?,1,0)',
                           [('سوبر ماركت',),('خضار',)])
            self.shops = [db.execute('INSERT INTO merchants(name,category,area,address,lat,lon) VALUES(?,?,?,?,0,0)',
                                     (name,category,'A','Test shop')).lastrowid
                          for name,category in [('Food','سوبر ماركت'),('Vegetables','خضار')]]
            self.rice,self.cucumber = [db.execute('INSERT INTO products(name,category,price,stock,merchant_id,catalog_preview) VALUES(?,?,?,100,?,1)',
                                                (name,category,price,shop)).lastrowid
                                      for (name,category,price),shop in zip([('أرز','سوبر ماركت',40),('خيار','خضار',20)],self.shops)]
            db.execute("""INSERT INTO orders(id,user_id,status,kind,customer,phone,area,address,payment,payment_status,created_at)
                VALUES(7,102,'delivered','products','Customer','01','A','Street','cash','confirmed',?)""",(server.now(),))
            db.execute("INSERT INTO order_items(order_id,product_id,name,quantity,unit_price) VALUES(7,?,'أرز',1,35)",(self.rice,))
        class Handler(server.Handler):
            def log_message(self, *args): pass
        self.http = server.ThreadingHTTPServer(('127.0.0.1', 0), Handler)
        self.thread = threading.Thread(target=self.http.serve_forever, daemon=True)
        self.thread.start()

    def tearDown(self):
        self.http.shutdown()
        self.http.server_close()
        self.thread.join()
        server.DB = self.previous_db
        self.temp.cleanup()

    def post(self, path, data, uid=1):
        req = Request(f'http://127.0.0.1:{self.http.server_port}/api/{path}', data=json.dumps(data).encode(), headers={'Authorization': f'Bearer catalog-token-{uid}', 'Content-Type': 'application/json'})
        try:
            with urlopen(req, timeout=5) as response: return response.status, json.load(response)
        except HTTPError as error:
            return error.code, json.load(error)

    def product(self, pid):
        with server.connect() as db: return dict(db.execute('SELECT * FROM products WHERE id=?', (pid,)).fetchone())

    def test_archive_removes_product_only_and_restore_stays_hidden(self):
        before = self.product(self.rice)
        self.assertEqual(self.post('product/archive', {'id': self.rice, 'confirm_name': 'أرز'})[0], 200)
        self.assertEqual((self.product(self.rice)['deleted'], self.product(self.rice)['active'], self.product(self.rice)['catalog_preview']), (1, 0, 0))
        self.assertEqual(self.product(self.cucumber)['active'], 1)
        with server.connect() as db:
            self.assertEqual(tuple(db.execute('SELECT product_id,name,unit_price FROM order_items WHERE order_id=7').fetchone()), (self.rice, 'أرز', 35))
        self.assertEqual(self.post('product/restore', {'id': self.rice})[0], 200)
        restored = self.product(self.rice)
        for key in ('name', 'price', 'stock', 'merchant_id', 'category'):
            self.assertEqual(restored[key], before[key])
        self.assertEqual((restored['deleted'], restored['active'], restored['catalog_preview']), (0, 0, 0))
        self.assertEqual(self.post('product/update', {'id': self.rice, 'price': 45, 'stock': 100, 'merchant_id': self.shops[0], 'active': True})[0], 200)
        self.assertEqual((self.product(self.rice)['price'], self.product(self.rice)['active']), (45, 1))

    def test_confirm_identity_and_authorization_before_archive(self):
        self.assertEqual(self.post('product/archive', {'id': self.rice, 'confirm_name': 'wrong'})[0], 400)
        for uid in (2, 3):
            self.assertIn(self.post('product/archive', {'id': self.rice, 'confirm_name': 'أرز'}, uid)[0], (401, 403))
            self.assertIn(self.post('product/restore', {'id': self.rice}, uid)[0], (401, 403))
        self.assertEqual(self.product(self.rice)['deleted'], 0)

    def test_deleted_category_cannot_restore_and_new_product_keeps_category(self):
        self.assertEqual(self.post('product', {'name': 'جزر', 'category': 'خضار', 'price': 12, 'stock': 100, 'merchant_id': self.shops[1]})[0], 200)
        self.assertEqual(self.product(self.cucumber+1)['category'], 'خضار')
        self.post('product/archive', {'id': self.rice, 'confirm_name': 'أرز'})
        with server.connect() as db: db.execute("UPDATE categories SET deleted=1 WHERE name='سوبر ماركت'")
        self.assertEqual(self.post('product/restore', {'id': self.rice})[0], 400)
        self.assertEqual(self.product(self.rice)['deleted'], 1)
