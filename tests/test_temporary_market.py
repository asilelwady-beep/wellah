import sqlite3
import unittest

import temporary_market


class TemporaryMarketCatalogTest(unittest.TestCase):
    def setUp(self):
        self.db = sqlite3.connect(":memory:")
        self.db.row_factory = sqlite3.Row
        self.db.executescript("""
            CREATE TABLE settings(key TEXT PRIMARY KEY, value TEXT NOT NULL);
            CREATE TABLE categories(name TEXT PRIMARY KEY, active INTEGER, deleted INTEGER, sort_order INTEGER);
            CREATE TABLE products(id INTEGER PRIMARY KEY, name TEXT, category TEXT,
                store_section TEXT, price REAL, price_pending INTEGER, active INTEGER,
                catalog_preview INTEGER, deleted INTEGER, image TEXT, merchant_id INTEGER,
                stock INTEGER, price_basis_weight_kg REAL, sale_step_grams INTEGER,
                min_weight_grams INTEGER, requires_prescription INTEGER);
            INSERT INTO settings VALUES ('temporary_market_mode','1');
            INSERT INTO categories VALUES ('سوبر ماركت',1,0,1),('خضار',1,0,2),
                ('فاكهة',1,0,3),('أدوية',1,0,4);
            INSERT INTO products VALUES
                (1,'صابون غسيل','سوبر ماركت','منظفات',41,0,1,0,0,'/soap.jpg',6,3,NULL,0,0,0),
                (2,'صابون غسيل','سوبر ماركت','منظفات',56,0,1,0,0,'/soap.jpg',7,8,NULL,0,0,0),
                (3,'طماطم','خضار','',12,0,0,1,0,'',NULL,0,NULL,250,0,0),
                (4,'دواء','أدوية','',15,0,1,0,0,'',NULL,5,NULL,0,0,1);
        """)

    def tearDown(self):
        self.db.close()

    def test_temporary_catalogue_zero_price_and_hidden_merchant(self):
        self.assertTrue(temporary_market.enabled(self.db))
        products = temporary_market.catalogue(self.db)
        self.assertEqual({p["name"] for p in products}, {"صابون غسيل", "طماطم"})
        self.assertTrue(all(p["price"] == 0 and p["price_pending"] == 1
                            and p["merchant_id"] is None for p in products))
        self.assertEqual([p["category"] for p in temporary_market.public_categories(self.db)],
                         ["سوبر ماركت", "خضار", "فاكهة"])
        original = self.db.execute("SELECT price,stock,active FROM products WHERE id=1").fetchone()
        self.assertEqual(tuple(original), (41, 3, 1))

    def test_unpriced_preview_item_is_orderable_without_mutating_stored_price(self):
        product = temporary_market.source_product(self.db, 3)
        self.assertEqual(product["name"], "طماطم")
        self.assertEqual(product["price"], 12)
        self.assertIsNone(temporary_market.source_product(self.db, 4))

    def test_switch_restores_normal_settings_without_data_loss(self):
        self.db.execute("UPDATE settings SET value='0' WHERE key='temporary_market_mode'")
        self.assertFalse(temporary_market.enabled(self.db))
        self.assertEqual(self.db.execute("SELECT COUNT(*) FROM products").fetchone()[0], 4)


if __name__ == "__main__":
    unittest.main()
