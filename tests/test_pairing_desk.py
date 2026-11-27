import json

from tests.pair_fixture import PairingCase, permit_of


class DeskTests(PairingCase):
    def _issue(self, round, desk, edition, sentence, notes):
        page = self.issue(round, desk, edition, sentence, notes)
        self.assertEqual(page.status, 201, page.html)
        return page

    def test_d1_receive_and_hand(self):
        sample = self.sample
        issued = self._issue("d1", "A", sample["old_edition"], sample["sentence"], sample["start_note"])
        permit = permit_of(issued)
        received = self.deliver("A", "d1", issued.permit_file())
        self.assertEqual(received.status, 201, received.html)
        page = self.A.get("/desk/d1")
        self.assertIn(f"hand-{permit}", page.forms)
        self.assertIn(f"void-{permit}", page.forms)
        handed = self.act("A", "d1", permit, "hand")
        self.assertEqual(handed.status, 201, handed.html)
        body = json.loads(handed.receipt_file())
        self.assertEqual((body["round"], body["desk"], body["permit"], body["edition"]),
                         ("d1", "A", permit, sample["old_edition"]))
        self.assertEqual(body["disposition"], "handed")

    def test_d1_wrong_desk_rejected(self):
        sample = self.sample
        issued = self._issue("d1", "A", sample["old_edition"], sample["sentence"], sample["start_note"])
        # 把甲的许可文件送到乙桌：桌号不符应退回
        wrong = self.deliver("B", "d1", issued.permit_file())
        self.assertEqual(wrong.status, 400)

    def test_d1_wrong_round_rejected(self):
        sample = self.sample
        issued = self._issue("d1", "A", sample["old_edition"], sample["sentence"], sample["start_note"])
        wrong = self.B.send("/desk/d9/receive", {"packet": issued.permit_file()})
        # 文件载有 d1，送到 d9 应退
        self.assertEqual(wrong.status, 400)

    def test_d2_one_handed_per_round(self):
        sample = self.sample
        first = self._issue("d2", "A", sample["old_edition"], sample["sentence"], sample["start_note"])
        self.deliver("A", "d2", first.permit_file())
        self.assertEqual(self.act("A", "d2", permit_of(first), "hand").status, 201)
        # 换件后第二张也不能再实交
        second = self.issue("d2", "A", sample["new_edition"], sample["sentence"], sample["stop_note"])
        self.assertEqual(second.status, 201)
        self.deliver("A", "d2", second.permit_file())
        self.assertEqual(self.act("A", "d2", permit_of(second), "hand").status, 409)

    def test_d2_mutually_exclusive(self):
        sample = self.sample
        issued = self._issue("d2", "A", sample["old_edition"], sample["sentence"], sample["start_note"])
        self.deliver("A", "d2", issued.permit_file())
        permit = permit_of(issued)
        self.assertEqual(self.act("A", "d2", permit, "void").status, 201)
        self.assertEqual(self.act("A", "d2", permit, "hand").status, 409)

    def test_d3_duplicate_returns_same_receipt(self):
        sample = self.sample
        issued = self._issue("d3", "A", sample["old_edition"], sample["sentence"], sample["start_note"])
        self.deliver("A", "d3", issued.permit_file())
        permit = permit_of(issued)
        first = self.act("A", "d3", permit, "hand")
        again = self.act("A", "d3", permit, "hand")
        self.assertEqual(again.status, 201)
        self.assertEqual(again.receipt_file(), first.receipt_file())

    def test_d3_reopen_regains_receipt(self):
        sample = self.sample
        issued = self._issue("d3", "A", sample["old_edition"], sample["sentence"], sample["start_note"])
        self.deliver("A", "d3", issued.permit_file())
        permit = permit_of(issued)
        handed = self.act("A", "d3", permit, "hand")
        # 重开甲桌库，仍能凭轮号领取实交回件
        from tests.http_fixture import station
        with station(self.paths["A"], desk="A") as reopened:
            page = reopened.get("/desk/d3")
            self.assertEqual(page.status, 200)
            self.assertEqual(len(page.papers), 1)
            retrieved = reopened.get(f"/desk/d3/receipts/{permit}")
            self.assertEqual(retrieved.status, 200)
            self.assertEqual(retrieved.html, handed.receipt_file())

    def test_d4_voided_paper_cannot_hand(self):
        sample = self.sample
        issued = self._issue("d4", "A", sample["old_edition"], sample["sentence"], sample["start_note"])
        self.deliver("A", "d4", issued.permit_file())
        permit = permit_of(issued)
        voided = self.act("A", "d4", permit, "void")
        self.assertEqual(voided.status, 201)
        self.assertEqual(self.act("A", "d4", permit, "hand").status, 409)
        # 重投同一旧的许可文件不能让已作废的纸重新实交
        self.deliver("A", "d4", issued.permit_file())
        self.assertEqual(self.act("A", "d4", permit, "hand").status, 409)

    def test_d5_history_survives_replay(self):
        sample = self.sample
        issued = self._issue("d5", "A", sample["old_edition"], sample["sentence"], sample["start_note"])
        self.deliver("A", "d5", issued.permit_file())
        expected = self.act("A", "d5", permit_of(issued), "void").receipt_file()
        from tests.http_fixture import station
        with station(self.paths["A"], desk="A") as reopened:
            again = reopened.send("/desk/d5/void", {"permit": permit_of(issued)})
            self.assertEqual(again.receipt_file(), expected)
            # 互斥处置在重开后仍为 409
            self.assertEqual(reopened.send("/desk/d5/hand", {"permit": permit_of(issued)}).status, 409)

    def test_d6_other_desk_file_cannot_be_viewed(self):
        sample = self.sample
        issued = self._issue("d6", "A", sample["old_edition"], sample["sentence"], sample["start_note"])
        self.deliver("A", "d6", issued.permit_file())
        # 乙桌库没有甲的许可，查阅固定纸样应 404
        page = self.B.get(f"/desk/d6/permits/{permit_of(issued)}")
        self.assertEqual(page.status, 404)
