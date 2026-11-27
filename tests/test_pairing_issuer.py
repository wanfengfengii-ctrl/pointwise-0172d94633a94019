import json

from tests.pair_fixture import PairingCase, permit_of


class PairingIssuerTests(PairingCase):
    def test_p1_preview_shows_print_and_selection(self):
        sample = self.sample
        page = self.preview("p1", "A", sample["old_edition"], sample["sentence"], sample["start_note"])
        self.assertEqual(page.status, 200)
        self.assertIn("issue", page.forms)
        self.assertEqual(page.forms["issue"].hidden["desk"], "A")
        self.assertEqual(page.forms["issue"].hidden["sentence"], str(sample["sentence"]))
        # 固定印样和所选词都出现在审看页
        self.assertIn("起", page.html)
        self.assertIn("请接着读", page.html)
        self.assertIn('data-words="起"', page.html)

    def test_p1_selection_must_be_in_sentence(self):
        sample = self.sample
        for note in (sample["gap_note"], sample["other_note"]):
            page = self.preview("p1", "A", sample["old_edition"], sample["sentence"], note)
            self.assertEqual(page.status, 400, page.html)
        wrong_sentence = self.preview("p1", "A", sample["new_edition"], sample["same_text_sentence"], sample["stop_note"])
        self.assertEqual(wrong_sentence.status, 400)

    def test_p1_unknown_edition(self):
        page = self.preview("p1", "A", 900000, self.sample["sentence"], self.sample["start_note"])
        self.assertEqual(page.status, 404)

    def test_p2_A_single_word_only(self):
        sample = self.sample
        page = self.preview("p2", "A", sample["new_edition"], sample["sentence"],
                            [sample["start_note"], sample["stop_note"]])
        # 甲只能选一条作接读词，多选在审看阶段即退回
        self.assertEqual(page.status, 400)
        # 换成一条后又可办理
        single = self.preview("p2", "A", sample["new_edition"], sample["sentence"], sample["stop_note"])
        self.assertEqual(single.status, 200)

    def test_p2_issue_returns_downloadable_permit(self):
        sample = self.sample
        page = self.issue("p2", "A", sample["old_edition"], sample["sentence"], sample["start_note"])
        self.assertEqual(page.status, 201)
        data = json.loads(page.permit_file())
        self.assertEqual(data["round"], "p2")
        self.assertEqual(data["desk"], "A")
        self.assertEqual(data["words"], ["起"])
        self.assertEqual(data["edition"], sample["old_edition"])
        self.assertEqual(data["sentence"], sample["sentence"])
        self.assertEqual(data["notes"], [sample["start_note"]])
        self.assertIn("payload", data)

    def test_p3_old_paper_blocks_stop_only(self):
        sample = self.sample
        issued = self.issue("p3", "A", sample["old_edition"], sample["sentence"], sample["start_note"])
        self.assertEqual(issued.status, 201)
        denied = self.issue("p3", "B", sample["new_edition"], sample["sentence"], sample["stop_note"])
        self.assertEqual(denied.status, 409)
        # 冲突页列出甲桌纸张与选词
        self.assertIn("起", denied.html)
        self.assertIn("permit", denied.html)
        allowed = self.issue("p3", "B", sample["new_edition"], sample["sentence"],
                             [sample["start_note"], sample["stop_note"]])
        self.assertEqual(allowed.status, 201)

    def test_p3_conflict_does_not_create_permit(self):
        sample = self.sample
        self.issue("p3", "A", sample["old_edition"], sample["sentence"], sample["start_note"])
        before = self._permit_count("p3")
        denied = self.issue("p3", "B", sample["new_edition"], sample["sentence"], sample["stop_note"])
        self.assertEqual(denied.status, 409)
        self.assertEqual(self._permit_count("p3"), before)

    def _permit_count(self, round):
        with self.workshop.connect() as conn:
            return conn.execute('SELECT COUNT(*) FROM pairing_permits WHERE round = ?', (round,)).fetchone()[0]

    def test_p4_unread_permit_counts(self):
        sample = self.sample
        # 甲许可从未下载，仍计入对桌核对。
        self.issue("p4", "A", sample["old_edition"], sample["sentence"], sample["start_note"])
        denied = self.issue("p4", "B", sample["new_edition"], sample["sentence"], sample["stop_note"])
        self.assertEqual(denied.status, 409)

    def test_p4_void_allows_stop_only(self):
        sample = self.sample
        issued = self.issue("p4", "A", sample["old_edition"], sample["sentence"], sample["start_note"])
        permit = permit_of(issued)
        self.deliver("A", "p4", issued.permit_file())
        voided = self.act("A", "p4", permit, "void")
        self.assertEqual(voided.status, 201)
        self.to_issuer("p4", voided.receipt_file())
        allowed = self.issue("p4", "B", sample["new_edition"], sample["sentence"], sample["stop_note"])
        self.assertEqual(allowed.status, 201)

    def test_p5_handed_receipt_fixes_paper(self):
        sample = self.sample
        issued = self.issue("p5", "A", sample["old_edition"], sample["sentence"], sample["start_note"])
        permit = permit_of(issued)
        self.deliver("A", "p5", issued.permit_file())
        handed = self.act("A", "p5", permit, "hand")
        self.assertEqual(handed.status, 201)
        receipt = handed.receipt_file()
        self.assertEqual(json.loads(receipt)["disposition"], "handed")
        # 回件扣在手上时乙只接停仍拒发
        self.assertEqual(
            self.issue("p5", "B", sample["new_edition"], sample["sentence"], sample["stop_note"]).status, 409)
        self.assertEqual(self.to_issuer("p5", receipt).status, 201)
        self.assertEqual(
            self.issue("p5", "B", sample["new_edition"], sample["sentence"], sample["stop_note"]).status, 409)
        # 乙接两词可获发
        self.assertEqual(self.issue(
            "p5", "B", sample["new_edition"], sample["sentence"],
            [sample["start_note"], sample["stop_note"]]).status, 201)

    def test_p6_one_exchange_per_desk(self):
        sample = self.sample
        first = self.issue("p6", "A", sample["old_edition"], sample["sentence"], sample["start_note"])
        self.to_issuer("p6", self._void(first))
        second = self.issue("p6", "A", sample["new_edition"], sample["sentence"], sample["stop_note"])
        self.assertEqual(second.status, 201)
        third = self.issue("p6", "A", sample["new_edition"], sample["sentence"], sample["stop_note"])
        self.assertEqual(third.status, 409)

    def _void(self, issued):
        permit = permit_of(issued)
        self.deliver("A", "p6", issued.permit_file())
        voided = self.act("A", "p6", permit, "void")
        return voided.receipt_file()

    def test_p7_pair_requires_both_receipts(self):
        sample = self.sample
        a = self.issue("p7", "A", sample["old_edition"], sample["sentence"], sample["start_note"])
        self.assertEqual(self.pair("p7").status, 409)
        a_permit = permit_of(a)
        self.deliver("A", "p7", a.permit_file())
        handed_a = self.act("A", "p7", a_permit, "hand")
        self.assertEqual(self.pair("p7").status, 409)
        self.to_issuer("p7", handed_a.receipt_file())
        self.assertEqual(self.pair("p7").status, 409)

    def test_p7_pair_result_fields(self):
        sample = self.sample
        a = self.issue("p7", "A", sample["old_edition"], sample["sentence"], sample["start_note"])
        b = self.issue("p7", "B", sample["new_edition"], sample["sentence"],
                       [sample["start_note"], sample["stop_note"]])
        for name, issued in (("A", a), ("B", b)):
            permit = permit_of(issued)
            self.deliver(name, "p7", issued.permit_file())
            handed = self.act(name, "p7", permit, "hand")
            self.assertEqual(self.to_issuer("p7", handed.receipt_file()).status, 201)
        paired = self.pair("p7")
        self.assertEqual(paired.status, 200)
        self.assertEqual(paired.reading, "起")
        page = self.browser.get("/pairing/p7")
        self.assertEqual(page.reading, "起")
        fields = {entry.attrs["data-pair-desk"]: entry for entry in page.pair_papers}
        self.assertEqual(set(fields), {"A", "B"})
        self.assertEqual(fields["A"].attrs["data-edition"], str(sample["old_edition"]))
        self.assertEqual(fields["B"].attrs["data-words"], "起,停")
        # 重复结对返回固定结果
        self.assertEqual(self.pair("p7").reading, "起")

    def _hand(self, round, name, issued):
        permit = permit_of(issued)
        self.deliver(name, round, issued.permit_file())
        return self.act(name, round, permit, "hand")

    def test_p8_invalid_receipts(self):
        sample = self.sample
        a = self.issue("p8", "A", sample["old_edition"], sample["sentence"], sample["start_note"])
        handed = self._hand("p8", "A", a)
        good = json.loads(handed.receipt_file())

        def invalid(**changes):
            data = dict(good)
            data.update(changes)
            return self.to_issuer("p8", json.dumps(data)).status

        self.assertEqual(invalid(round="other"), 400)          # 错轮
        self.assertEqual(invalid(desk="B"), 400)               # 错桌
        self.assertEqual(invalid(permit="missing"), 404)       # 未知许可
        self.assertEqual(invalid(edition=999), 400)            # 与原件不符
        self.assertEqual(invalid(disposition="bogus"), 400)    # 处置无效
        bad_json = self.browser.send("/pairing/p8/receipt", {"packet": "not json"})
        self.assertEqual(bad_json.status, 400)
        # 有效回件已收到；重复收到同一回件不改变办理结果
        self.assertEqual(self.to_issuer("p8", handed.receipt_file()).status, 201)

    def test_p8_pair_incompatible_is_409(self):
        sample = self.sample
        # 正常入口在签发时就拦住不相容组合；这里直接构造两张不相容的实交回件，
        # 核对 pair 端点本身仍会以 409 拒绝（发许可前的核对无法覆盖的通道）。
        a = self.issue("p8", "A", sample["old_edition"], sample["sentence"], sample["start_note"])
        b = self.issue("p8", "B", sample["new_edition"], sample["sentence"],
                       [sample["start_note"], sample["stop_note"]])
        self.assertEqual((a.status, b.status), (201, 201))
        self._hand("p8", "A", a)
        self._hand("p8", "B", b)
        with self.workshop.connect() as conn:
            # 把乙的实交许可改到另一个同文句，制造不相容的两张实交纸
            conn.execute(
                "UPDATE pairing_permits SET sentence = ? WHERE permit = ?",
                (sample["same_text_sentence"], permit_of(b)),
            )
            conn.execute(
                "UPDATE pairing_receipts SET disposition = 'handed' WHERE permit = ?",
                (permit_of(a),),
            )
            conn.execute(
                "UPDATE pairing_receipts SET disposition = 'handed' WHERE permit = ?",
                (permit_of(b),),
            )
        self.assertEqual(self.pair("p8").status, 409)

    def test_p9_void_then_hand_conflict_receipt(self):
        sample = self.sample
        a = self.issue("p9", "A", sample["old_edition"], sample["sentence"], sample["start_note"])
        permit = permit_of(a)
        self.deliver("A", "p9", a.permit_file())
        voided = self.act("A", "p9", permit, "void")
        receipt = voided.receipt_file()
        self.assertEqual(self.to_issuer("p9", receipt).status, 201)
        # 同处置重投不改变结果
        self.assertEqual(self.to_issuer("p9", receipt).status, 201)
        # 同许可互斥处置的回件被拒
        conflicting = json.loads(receipt)
        conflicting["disposition"] = "handed"
        denied = self.to_issuer("p9", json.dumps(conflicting))
        self.assertIn(denied.status, (409, 400))

