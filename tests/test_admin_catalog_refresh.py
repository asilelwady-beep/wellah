import base64
import hashlib
import json
import os
import tempfile
import threading
import time
import unittest
from pathlib import Path
from urllib.request import Request, urlopen
from unittest.mock import patch
import server
import test_trip_proximity as fixtures


class StoreDraftReplacementTests(unittest.TestCase):
    def test_archive_store_products_is_scoped_and_recoverable(self):
        app = fixtures.TripProximityTests()
        app.setUp()
        self.addCleanup(app.doCleanups)
        with server.connect() as db:
            shop, other_shop = [
                db.execute("INSERT INTO merchants(name,category,area,address,lat,lon) VALUES(?,'سوبر ماركت','A','Street',30,31)",
                           (name,)).lastrowid for name in ('New Grocery', 'Other Grocery')
            ]
            active = db.execute("INSERT INTO products(name,category,price,stock,merchant_id,active) VALUES('Active','سوبر ماركت',20,6,?,1)", (shop,)).lastrowid
            db.execute("INSERT INTO products(name,category,price,stock,merchant_id,active) VALUES('Draft','سوبر ماركت',0,0,?,0)", (shop,))
            other = db.execute("INSERT INTO products(name,category,price,stock,merchant_id,active) VALUES('Other','سوبر ماركت',20,6,?,1)", (other_shop,)).lastrowid
            before = server.admin_catalog_state(db)['admin_catalog_revision']
        path = '/api/products/archive-store'
        payload = {'merchant_id':shop, 'confirm_name':'New Grocery', 'expected_count':2}
        self.assertEqual(app.request(app.customer, path, payload)[0], 403)
        self.assertEqual(app.request(app.owner, path, {**payload, 'expected_count':1})[0], 400)
        self.assertEqual(app.request(app.owner, path, {**payload, 'confirm_name':'Other Grocery'})[0], 400)
        with server.connect() as db:
            self.assertEqual(server.admin_catalog_state(db)['admin_catalog_revision'], before)
        self.assertEqual(app.post(app.owner, path, payload), {'ok':True,'merchant_id':shop,'archived':2})
        with server.connect() as db:
            catalog = server.admin_catalog_state(db, before)
            self.assertFalse(catalog['admin_catalog_unchanged'])
            self.assertEqual(sum(p['merchant_id']==shop for p in catalog['archived_products']), 2)
            self.assertFalse(any(p['merchant_id']==shop for p in catalog['products']))
            self.assertEqual(db.execute('SELECT active,deleted FROM products WHERE id=?', (other,)).fetchone()[:], (1,0))
        app.post(app.owner, '/api/product/restore', {'id':active})
        with server.connect() as db:
            self.assertEqual(db.execute('SELECT price,stock,active,deleted FROM products WHERE id=?', (active,)).fetchone()[:], (20,6,0,0))

    def test_photo_import_stores_uploaded_jpeg_without_changing_the_draft(self):
        app = fixtures.TripProximityTests()
        app.setUp()
        self.addCleanup(app.doCleanups)
        with server.connect() as db:
            shop = db.execute("INSERT INTO merchants(name,category,area,address,lat,lon) VALUES('Photo upload shop','سوبر ماركت','A','Street',30,31)").lastrowid
            db.execute("INSERT INTO products(name,category,price,stock,active,merchant_id,price_pending) VALUES('Draft cake','سوبر ماركت',0,0,0,?,1)", (shop,))
        jpeg = server.catalog_photo_bytes('/product-photo-3817.jpg')
        image = 'data:image/jpeg;base64,' + base64.b64encode(jpeg).decode('ascii')
        url = '/banner-image/' + hashlib.sha256(jpeg).hexdigest() + '.jpg'
        row = {'name':'Draft cake', 'image':image, 'credit':'Example source'}
        path = '/api/products/import-store-photos'
        invalid = {'merchant_id':shop, 'rows':[row, {**row, 'name':'Unknown draft'}]}
        self.assertEqual(app.request(app.owner, path, invalid)[0], 400)
        with server.connect() as db:
            self.assertIsNone(db.execute("SELECT jpeg FROM banner_images WHERE digest=?", (hashlib.sha256(jpeg).hexdigest(),)).fetchone())
        payload = {'merchant_id':shop, 'rows':[row]}
        self.assertEqual(app.post(app.owner, path, payload), {'updated':1,'skipped':0})
        self.assertEqual(app.post(app.owner, path, payload), {'updated':0,'skipped':1})
        with server.connect() as db:
            saved = db.execute('SELECT image,image_credit,price,stock,active,price_pending FROM products WHERE merchant_id=?', (shop,)).fetchone()
            self.assertEqual(tuple(saved), (url,'Example source',0,0,0,1))
            self.assertEqual(db.execute('SELECT jpeg FROM banner_images WHERE digest=?', (hashlib.sha256(jpeg).hexdigest(),)).fetchone()[0], jpeg)

    def test_store_photo_import_can_reuse_a_served_archive_photo(self):
        app = fixtures.TripProximityTests()
        app.setUp()
        self.addCleanup(app.doCleanups)
        image = '/product-photo-3817.jpg'
        with server.connect() as db:
            shop = db.execute("INSERT INTO merchants(name,category,area,address,lat,lon) VALUES('Photo source shop','سوبر ماركت','A','Street',30,31)").lastrowid
            db.execute("INSERT INTO products(name,category,price,stock,active,merchant_id,price_pending) VALUES('Draft bottle','سوبر ماركت',0,0,0,?,1)", (shop,))
            db.execute("UPDATE products SET image='' WHERE image=?", (image,))
        path = '/api/products/import-store-photos'
        self.assertEqual(app.request(app.owner, path, {'merchant_id':shop, 'rows':[{'name':'Draft bottle','image':'/product-photo-9999999999.jpg'}]})[0], 400)
        result = app.post(app.owner, path, {'merchant_id':shop, 'rows':[{'name':'Draft bottle','image':image}]})
        self.assertEqual(result, {'updated':1,'skipped':0})
        with server.connect() as db:
            saved = db.execute('SELECT image,price_pending,active FROM products WHERE merchant_id=?', (shop,)).fetchone()
            self.assertEqual(tuple(saved), (image,1,0))

    def test_photo_import_changes_only_images_and_keeps_existing_photos(self):
        app = fixtures.TripProximityTests()
        app.setUp()
        self.addCleanup(app.doCleanups)
        with server.connect() as db:
            shop = db.execute("INSERT INTO merchants(name,category,area,address,lat,lon) VALUES('Photo shop','سوبر ماركت','A','Street',30,31)").lastrowid
            product = db.execute("""INSERT INTO products(name,category,price,stock,active,merchant_id,price_pending)
                VALUES('Image draft','سوبر ماركت',0,0,0,?,1)""", (shop,)).lastrowid
        image = 'https://openfoodfacts-images.s3.eu-west-3.amazonaws.com/data/576/046/673/0464/1.400.jpg'
        payload = {'merchant_id':shop,'rows':[{'name':'Image draft','image':image,'credit':'Contributor'}]}
        path = '/api/products/import-store-photos'
        self.assertEqual(app.request(app.customer, path, payload)[0], 403)
        invalid = {**payload, 'rows':[*payload['rows'], {'name':'Other shop','image':image,'credit':'Contributor'}]}
        self.assertEqual(app.request(app.owner, path, invalid)[0], 400)
        self.assertEqual(app.post(app.owner, path, payload), {'updated':1,'skipped':0})
        self.assertEqual(app.post(app.owner, path, payload), {'updated':0,'skipped':1})
        with server.connect() as db:
            result = db.execute('SELECT image,image_credit,price,stock,active,price_pending FROM products WHERE id=?', (product,)).fetchone()
            self.assertEqual(tuple(result), (image,'Contributor',0,0,0,1))

    def test_replacement_is_scoped_and_uses_photos_or_illustrations(self):
        app = fixtures.TripProximityTests()
        app.setUp()
        self.addCleanup(app.doCleanups)
        with server.connect() as db:
            shop = db.execute("INSERT INTO merchants(name,category,area,address,lat,lon) VALUES('Draft shop','سوبر ماركت','A','Street',30,31)").lastrowid
            draft = db.execute("INSERT INTO products(name,category,price,stock,active,merchant_id,price_pending) VALUES('Old draft','سوبر ماركت',0,0,0,?,1)", (shop,)).lastrowid
            db.execute("INSERT INTO products(name,category,price,stock,active,merchant_id) VALUES('Keep me','سوبر ماركت',12,10,1,?)", (shop,))
            db.execute("INSERT INTO products(name,category,price,stock,image) VALUES('Photo product','سوبر ماركت',10,10,'/product-photo-17964.jpg')")
            revision = db.execute('SELECT revision FROM admin_catalog_revision WHERE id=1').fetchone()[0]
        path = '/api/products/replace-store-drafts'
        payload = dict(merchant_id=shop, confirm_shop='Draft shop', draft_count=1,
                       catalog_revision=revision, rows=[{'name':'Photo product'}, {'name':'No photo'}])
        self.assertEqual(app.request(app.customer, path, payload)[0], 403)
        self.assertEqual(app.request(app.owner, path, {**payload, 'draft_count': 2})[0], 400)
        result = app.post(app.owner, path, payload)
        self.assertEqual(result, {'created':2,'archived':1,'photos':1,'illustrations':1,'retained':0})
        self.assertEqual(app.request(app.owner, path, payload)[0], 400)
        with server.connect() as db:
            saved = {p['name']:p for p in db.execute('SELECT * FROM products WHERE merchant_id=?', (shop,))}
            self.assertEqual(saved['Old draft']['id'], draft)
            self.assertEqual(saved['Old draft']['deleted'], 1)
            self.assertEqual(saved['Keep me']['price'], 12)
            self.assertEqual(saved['Photo product']['image'], '/product-photo-17964.jpg')
            illustrated = saved['No photo']
            self.assertEqual(illustrated['image'], '/product-illustration/' + str(illustrated['id']) + '.svg')
            for name in ('Photo product', 'No photo'):
                self.assertEqual((saved[name]['price'], saved[name]['active'], saved[name]['price_pending']), (0,0,1))

class AdminCatalogRefreshTests(unittest.TestCase):
    def test_full_delta_invalidation_and_old_clients(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(server, 'DB', Path(tmp)/'test.sqlite3'), patch.dict(os.environ, {'WALLAHA_ADMIN_PASSWORD':'test-only-password-123'}):
            server.init()
            with server.connect() as db:
                uid=db.execute("SELECT id FROM users WHERE role='admin'").fetchone()['id']
                db.execute('INSERT INTO sessions(token_hash,user_id,expires) VALUES(?,?,?)',(hashlib.sha256(b'test-token').hexdigest(),uid,int(time.time())+300))
            with server.connect() as reader, server.connect() as writer:
                self.assertEqual(reader.execute("PRAGMA journal_mode").fetchone()[0], "wal")
                reader.execute("BEGIN")
                reader.execute("SELECT * FROM settings").fetchall()
                writer.execute("UPDATE settings SET value=value")
                writer.commit()  # An open dashboard read must not block saves.
                reader.rollback()
            class Quiet(server.Handler):
                def log_message(self,*args): pass
            http=server.ThreadingHTTPServer(('127.0.0.1',0),Quiet)
            thread=threading.Thread(target=http.serve_forever,daemon=True);thread.start()
            def get(revision='',summary=False):
                req=Request(f'http://127.0.0.1:{http.server_port}/api/state'+('?admin_catalog=summary' if summary else '?admin_catalog_revision='+revision if revision else ''),headers={'Authorization':'Bearer test-token'})
                with urlopen(req,timeout=15) as response: return json.load(response)
            try:
                before=time.perf_counter();full=get();full_time=time.perf_counter()-before
                self.assertTrue(full['products'])
                lightweight=get(summary=True)
                self.assertFalse(lightweight['admin_products_loaded'])
                self.assertEqual(lightweight['products'],[])
                self.assertNotIn('admin_catalog_revision',lightweight)
                self.assertEqual(lightweight['orders'],full['orders'])
                self.assertEqual(lightweight['customers'],full['customers'])
                self.assertTrue(get()['admin_products_loaded'])
                print(f"Initial summary: {len(json.dumps(lightweight))} bytes")
                revision=full['admin_catalog_revision']
                before=time.perf_counter();delta=get(revision);delta_time=time.perf_counter()-before
                self.assertTrue(delta['admin_catalog_unchanged'])
                self.assertNotIn('products',delta)
                self.assertNotIn('draft_catalog',delta)
                self.assertIn('customers',delta)
                self.assertIn('orders',delta)
                self.assertLess(len(json.dumps(delta)),len(json.dumps(full)))
                print(f"Local fixture: full={len(json.dumps(full))} bytes/{full_time:.3f}s; unchanged={len(json.dumps(delta))} bytes/{delta_time:.3f}s")
                pid=full['products'][0]['id']
                with server.connect() as db: db.execute('UPDATE products SET price=123.45 WHERE id=?',(pid,))
                changed=get(revision)
                self.assertFalse(changed['admin_catalog_unchanged'])
                self.assertEqual(next(p for p in changed['products'] if p['id']==pid)['price'],123.45)
                for table,sql in [('categories','UPDATE categories SET active=1-active WHERE name=(SELECT name FROM categories LIMIT 1)'),('merchants',"INSERT INTO merchants(name,category,area,address,lat,lon) VALUES('test','سوبر ماركت','test','test',29.8,31.2)")]:
                    revision=changed['admin_catalog_revision']
                    with server.connect() as db: db.execute(sql)
                    changed=get(revision)
                    self.assertFalse(changed['admin_catalog_unchanged'],table)
                self.assertIn('products',get())  # Existing installed clients keep receiving full data.
                with server.connect() as db:
                    revision=server.admin_catalog_state(db)['admin_catalog_revision']
                    db.execute('UPDATE products SET price=1 WHERE id=?',(pid,));db.rollback()
                    self.assertEqual(server.admin_catalog_state(db)['admin_catalog_revision'],revision)
            finally:
                http.shutdown();http.server_close();thread.join()
