from base64 import b64encode
from io import BytesIO
import unittest

from openpyxl import Workbook

import server
import test_store_handoff as fixtures


def workbook_upload(rows):
    workbook = Workbook()
    for row in rows:
        workbook.active.append(row)
    stream = BytesIO()
    workbook.save(stream)
    workbook.close()
    return {'filename': 'products.xlsx', 'file': b64encode(stream.getvalue()).decode()}


class CatalogFileImportTest(unittest.TestCase):
    def setUp(self):
        self.fixture = fixtures.StoreHandoffTest()
        self.addCleanup(self.fixture.doCleanups)
        self.fixture.setUp()
        self.app = self.fixture.app
        self.path = '/api/products/import-file'

    def test_merchant_upload_preview_confirmation_and_retry(self):
        upload = workbook_upload([
            ['اسم المنتج', 'السعر', 'المخزون', 'وحدة البيع'],
            ['جبنة شيدر استيراد', '٢٠٠٫٥٠', 2.125, 'كيلو'],
            ['عصير استيراد', 15, 0, 'قطعة'],
        ])
        merchant = self.fixture.store_user
        preview = self.app.post(merchant, self.path, {**upload, 'action': 'preview'})
        self.assertEqual((preview['new'], preview['published'], preview['hidden']), (2, 1, 1))
        self.assertEqual(preview['sample'][0]['sale_step_grams'], 1)
        with server.connect() as db:
            self.assertFalse(db.execute("SELECT 1 FROM products WHERE name='جبنة شيدر استيراد'").fetchone())
        result = self.app.post(merchant, self.path, {**upload, 'action': 'confirm'})
        self.assertEqual((result['new'], result['published'], result['hidden']), (2, 1, 1))
        retry = self.app.post(merchant, self.path, {**upload, 'action': 'confirm'})
        self.assertEqual((retry['new'], retry['skipped']), (0, 2))
        _, catalog = self.app.request(self.app.customer, '/api/catalog')
        cheese = next(product for product in catalog['products'] if product['name'] == 'جبنة شيدر استيراد')
        self.assertEqual((cheese['merchant_id'], cheese['price'], cheese['stock'], cheese['sale_step_grams']),
                         (self.fixture.store, 200.50, 2.125, 1))
        self.assertFalse(any(product['name'] == 'عصير استيراد' for product in catalog['products']))

    def test_admin_scope_and_invalid_batch_rollback(self):
        upload = workbook_upload([
            ['name', 'price', 'stock', 'unit', 'weight_step_g'],
            ['Wholesale Cheddar', 200, 1, 'kg', 50],
        ])
        confirm = {**upload, 'action': 'confirm', 'merchant_id': self.fixture.other_store}
        self.assertEqual(self.app.request(self.fixture.store_user, self.path, confirm)[0], 400)
        self.assertEqual(self.app.request(self.app.customer, self.path, confirm)[0], 403)
        self.assertEqual(self.app.post(self.app.owner, self.path, confirm)['published'], 1)

        invalid = workbook_upload([
            ['name', 'price', 'stock'],
            ['Product before invalid row', 12, 2],
            ['Invalid stock', 12, 2.5],
        ])
        status, result = self.app.request(self.app.owner, self.path, {**confirm, **invalid})
        self.assertEqual(status, 400)
        self.assertIn('صف 3', result['error'])
        with server.connect() as db:
            product = db.execute("SELECT * FROM products WHERE name='Wholesale Cheddar'").fetchone()
            self.assertEqual((product['merchant_id'], product['sale_step_grams']), (self.fixture.other_store, 50))
            self.assertFalse(db.execute("SELECT 1 FROM products WHERE name='Product before invalid row'").fetchone())
