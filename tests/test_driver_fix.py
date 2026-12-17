import unittest
import time
from server import driver_sample_quality, now


class DriverFixTests(unittest.TestCase):
    def test_network_and_stale_fixes_cannot_replace_precise_gps(self):
        clock = time.time()
        last = dict(location_at=now(), gps_accuracy=12, gps_measured_ms=clock*1000-1000)
        for sample in [{}, dict(accuracy_m=2000, fix_ms=clock*1000),
                       dict(accuracy_m=125, fix_ms=clock*1000),
                       dict(accuracy_m=8, fix_ms=clock*1000-3000)]:
            self.assertIsNone(driver_sample_quality(last, sample, clock))
        self.assertEqual(driver_sample_quality(last, dict(accuracy_m=9, fix_ms=clock*1000), clock),
                         (9, clock*1000))

    def test_usable_fixes_and_legacy_updates(self):
        clock = time.time()
        last = dict(location_at=None, gps_accuracy=None, gps_measured_ms=None)
        self.assertEqual(driver_sample_quality(last, {}, clock), (None, None))
        self.assertEqual(driver_sample_quality(last, dict(accuracy_m=65, fix_ms=clock*1000), clock),
                         (65, clock*1000))
        self.assertIsNone(driver_sample_quality(last, dict(accuracy_m=2000, fix_ms=clock*1000), clock))
