import copy
import unittest

from server import customer_snapshot_images


class CustomerImagesTest(unittest.TestCase):
    def test_shared_catalog_and_legacy_response(self):
        photo = 'data:image/jpeg;base64,' + 'A' * 2000
        catalog = [['id', 'image'], [[1, photo], [2, '/icon.svg']]]
        original = dict(products_packed=catalog, merchants=[{'image': photo}],
                        orders=[dict(driver_photo=photo, items=[{'image': photo}])])
        for mode in ('', 'refs', 'lite'):
            view = copy.deepcopy(original)
            shared = view['products_packed']
            customer_snapshot_images(view, mode)
            self.assertEqual(shared, catalog)
            if not mode:
                self.assertEqual(view, original)
                continue
            self.assertEqual(view['products_packed'][1][1][1], '/icon.svg')
            self.assertEqual(view.get('snapshot_images', []), [photo] if mode == 'refs' else [])
            replacement = 0 if mode == 'refs' else ''
            self.assertEqual(view['orders'][0]['driver_photo'], replacement)
            self.assertEqual(view['orders'][0]['items'][0]['image'], replacement)
            self.assertEqual(view['merchants'][0]['image'], replacement)
            self.assertEqual(view['products_packed'][1][0][1], replacement)
