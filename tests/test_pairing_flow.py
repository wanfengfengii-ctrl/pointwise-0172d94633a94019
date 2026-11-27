import unittest

from pairing.flow import scenario


class PairingFlowTests(unittest.TestCase):
    """按 PAIR-READING.md 的手算预期核对实际双桌办理结果。"""

    @classmethod
    def setUpClass(cls):
        cls.results = scenario()

    def test_r1_unread_permit_blocks_stop_only(self):
        self.assertEqual(self.results["r1"]["甲旧纸签发"], 201)
        self.assertEqual(self.results["r1"]["乙只接停"], 409)
        self.assertEqual(self.results["r1"]["乙接两词"], 201)

    def test_r2_held_receipt_and_pair(self):
        self.assertEqual(self.results["r2"]["回件扣手乙只接停"], 409)
        self.assertEqual(self.results["r2"]["乙接两词"], 201)
        self.assertEqual(self.results["r2"]["接读词"], "起")

    def test_r3_void_release_and_exchange(self):
        self.assertEqual(self.results["r3"]["甲离线作废"], 201)
        self.assertEqual(self.results["r3"]["作废后乙只接停"], 201)
        self.assertEqual(self.results["r3"]["甲换件"], 201)
        self.assertEqual(self.results["r3"]["甲再次换件"], 409)
        self.assertEqual(self.results["r3"]["接读词"], "停")

    def test_reopen_regains(self):
        self.assertTrue(self.results["reopen"]["甲桌可复领"])
        self.assertEqual(self.results["reopen"]["签发台接读词"], "停")
        self.assertEqual(self.results["reopen"]["重投旧许可实交"], 409)

    def test_r4_late_receipts(self):
        self.assertEqual(self.results["r4"]["迟到实交回件乙只接停"], 409)
        self.assertEqual(self.results["r4"]["迟到实交回件乙接两词"], 201)
        self.assertEqual(self.results["r4"]["迟到作废回件前乙只接停"], 409)
        self.assertEqual(self.results["r4"]["迟到作废回件后乙只接停"], 201)


if __name__ == "__main__":
    unittest.main()
