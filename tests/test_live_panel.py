import unittest
import struct
from notebook.male_trend import hm_stage
from notebook.live_player import decode_waypoint


class LivePanelTests(unittest.TestCase):
    def test_hm_thresholds(self):
        for ratio, stage in [(0, "逆向养猎"), (.8, "自然种群"), (1.2, "轻度养猎"),
                             (2, "中度养猎"), (3, "深度养猎"), (5, "极限养猎")]:
            self.assertEqual(hm_stage(ratio * .01, .01)[1], stage)
        self.assertIsNone(hm_stage(0, 0)[0])

    def test_personal_waypoint(self):
        data = bytearray(68)
        struct.pack_into("<fff4xQ", data, 0, -7753.5, 1579, -10389.25, 0x123456789)
        self.assertIsNone(decode_waypoint(data))
        data[67] = 1
        self.assertEqual(decode_waypoint(data), (-7753.5, -10389.25))
        self.assertIsNone(decode_waypoint(data[:20]))
        data[16] = 0
        self.assertIsNone(decode_waypoint(data))
        data[16] = 0x89
        struct.pack_into("<f", data, 0, float("nan"))
        self.assertIsNone(decode_waypoint(data))
