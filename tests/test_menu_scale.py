import gzip
import json
import sqlite3
import unittest
from unittest.mock import patch

import server


class MenuScaleTests(unittest.TestCase):
    def test_scope_and_transfer(self):
        with sqlite3.connect(':memory:') as db:
            db.executescript('CREATE TABLE products(merchant_id, stock); CREATE TABLE merchants(id,discount); CREATE TABLE categories(name);')
            server.init_menu_versions(db)
            def versions():
                return [server.menu_version(db, i) for i in (1, 2, 3)]
            def changes(statement):
                before = versions()
                db.execute(statement)
                return [i for i, (old, new) in enumerate(zip(before, versions()), 1) if old != new]
            self.assertEqual(changes('INSERT INTO products VALUES(1,20)'), [1])
            self.assertEqual(changes('UPDATE products SET stock=19'), [1])
            self.assertEqual(changes('UPDATE products SET merchant_id=2'), [1,2])
            self.assertEqual(changes('DELETE FROM products'), [2])
            self.assertEqual(changes('INSERT INTO merchants VALUES(2,5)'), [2])
            self.assertEqual(changes('UPDATE merchants SET discount=10'), [2])
            self.assertEqual(changes("INSERT INTO categories VALUES('food')"), [1,2,3])

    def test_only_public_arrays_are_shared(self):
        with patch.object(server, '_catalog_zip', None), patch.object(server, '_packed_products_cache', None):
            for revision in ('one','two'):
                shared = dict(products_packed=[['name'], [['منتج'+revision]]], draft_catalog_packed=[[],[]])
                server._packed_products_cache = (revision, shared)
                for user in (1, 2):
                    data = dict(shared, user={'id': user}, orders=[user])
                    self.assertEqual(json.loads(gzip.decompress(server.gzip_catalog_response(data))), data)
                self.assertIsNone(server.gzip_catalog_response(dict(shared, products_packed=[])))
