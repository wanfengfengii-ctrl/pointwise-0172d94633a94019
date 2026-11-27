"""双桌领读的实际办理：放行、拒发、离线实交/作废、换件与结对。"""
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import pair_fixture as fixture


def require_equal(label, actual, expected):
    if actual != expected:
        raise AssertionError(f"{label}: expected {expected!r}, got {actual!r}")


def require(condition, label):
    if not condition:
        raise AssertionError(label)


class Round:
    def __init__(self, lab, number):
        self.lab = lab
        self.number = number
        self.issuer = lab.issuer
        self.A = lab.A
        self.B = lab.B
        self.sample = lab.sample

    def preview(self, desk, edition, sentence, notes):
        query = f"desk={desk}&edition={edition}&sentence={sentence}&notes={','.join(map(str, _as_list(notes)))}"
        return self.issuer.get(f"/pairing/{self.number}/preview?{query}")

    def issue(self, desk, edition, sentence, notes):
        return self.issuer.post(self.preview(desk, edition, sentence, notes), "issue")

    def desk_browser(self, name):
        return self.A if name == "A" else self.B

    def deliver(self, name, permit_file):
        return self.desk_browser(name).send(f"/desk/{self.number}/receive", {"packet": permit_file})

    def act(self, name, permit, action):
        return self.desk_browser(name).send(f"/desk/{self.number}/{action}", {"permit": permit})

    def receive_receipt(self, text):
        return self.issuer.send(f"/pairing/{self.number}/receipt", {"packet": text})

    def pair(self):
        return self.issuer.send(f"/pairing/{self.number}/pair", {})

    def page(self):
        return self.issuer.get(f"/pairing/{self.number}")


def _as_list(value):
    if isinstance(value, (list, tuple)):
        return list(value)
    return [value]


def _permit_of(permit_file):
    return json.loads(permit_file)["permit"]


def scenario():
    """返回按约定手算的预期与两桌实际办理的结果。"""
    results = {}
    with TemporaryDirectory(prefix="paired-reading-flow-") as directory:
        with fixture.Lab(directory) as lab:
            s = lab.sample
            old, new = s["old_edition"], s["new_edition"]
            sentence, start, stop = s["sentence"], s["start_note"], s["stop_note"]

            # 轮一：甲旧纸已签未下载，乙只接「停」应拒，乙能接两词可获发。
            one = Round(lab, "r1")
            issued_a = one.issue("A", old, sentence, start)
            require_equal("r1 甲旧纸签发", issued_a.status, 201)
            only_stop = one.issue("B", new, sentence, stop)
            require_equal("r1 乙只接停拒发", only_stop.status, 409)
            require("r1 拒发列出甲纸" in only_stop.html or "对桌" in only_stop.html, "r1 拒发页应列出冲突纸")
            both = one.issue("B", new, sentence, [start, stop])
            require_equal("r1 乙能接两词获发", both.status, 201)
            results["r1"] = {
                "甲旧纸签发": issued_a.status,
                "乙只接停": only_stop.status,
                "乙接两词": both.status,
                "乙许可词": json.loads(both.permit_file())["words"],
            }

            # 轮二：甲旧纸离线实交、回件扣在手上；乙只接「停」仍拒，能接两词可发。
            two = Round(lab, "r2")
            a2 = two.issue("A", old, sentence, start)
            fa2 = a2.permit_file()
            two.deliver("A", fa2)
            held = two.act("A", _permit_of(fa2), "hand")
            require_equal("r2 甲离线实交", held.status, 201)
            held_receipt = held.receipt_file()
            while_held = two.issue("B", new, sentence, stop)
            require_equal("r2 回件扣手时乙只接停拒发", while_held.status, 409)
            b2 = two.issue("B", new, sentence, [start, stop])
            require_equal("r2 乙接两词获发", b2.status, 201)
            fb2 = b2.permit_file()
            two.deliver("B", fb2)
            hb2 = two.act("B", _permit_of(fb2), "hand")
            require_equal("r2 乙离线实交", hb2.status, 201)
            # 回件未齐不能结对
            require_equal("r2 单边回件不能结对", two.pair().status, 409)
            got_a = two.receive_receipt(held_receipt)
            require_equal("r2 甲回件送达", got_a.status, 201)
            require_equal("r2 单边回件仍不能结对", two.pair().status, 409)
            got_b = two.receive_receipt(hb2.receipt_file())
            require_equal("r2 乙回件送达", got_b.status, 201)
            paired2 = two.pair()
            require_equal("r2 结对", paired2.status, 200)
            require_equal("r2 接读词", paired2.reading, "起")
            results["r2"] = {
                "甲离线实交": held.status, "回件扣手乙只接停": while_held.status,
                "乙接两词": b2.status, "接读词": paired2.reading,
            }

            # 轮三：甲旧纸离线作废；乙只接「停」随之放行；甲换「停」后与乙「停」结对。
            three = Round(lab, "r3")
            a3 = three.issue("A", old, sentence, start)
            fa3 = a3.permit_file()
            three.deliver("A", fa3)
            voided = three.act("A", _permit_of(fa3), "void")
            require_equal("r3 甲离线作废", voided.status, 201)
            three.receive_receipt(voided.receipt_file())
            b3 = three.issue("B", new, sentence, stop)
            require_equal("r3 作废后乙只接停放行", b3.status, 201)
            # 重投原处置复领原回件，互斥处置 409
            re_void = three.act("A", _permit_of(fa3), "void")
            require_equal("r3 重投作废复领", (re_void.status, re_void.receipt_file()), (201, voided.receipt_file()))
            require_equal("r3 作废后实交互斥", three.act("A", _permit_of(fa3), "hand").status, 409)
            # 甲换一次到新纸「停」
            exchanged = three.issue("A", new, sentence, stop)
            require_equal("r3 甲换件", exchanged.status, 201)
            require_equal("r3 甲再次换件受限", three.issue("A", new, sentence, stop).status, 409)
            fa3b = exchanged.permit_file()
            three.deliver("A", fa3b)
            ha3 = three.act("A", _permit_of(fa3b), "hand")
            require_equal("r3 甲换后实交", ha3.status, 201)
            three.receive_receipt(ha3.receipt_file())
            three.deliver("B", b3.permit_file())
            hb3 = three.act("B", _permit_of(b3.permit_file()), "hand")
            require_equal("r3 乙实交", hb3.status, 201)
            three.receive_receipt(hb3.receipt_file())
            paired3 = three.pair()
            require_equal("r3 结对", paired3.status, 200)
            require_equal("r3 接读词", paired3.reading, "停")
            results["r3"] = {
                "甲离线作废": voided.status, "作废后乙只接停": b3.status,
                "甲换件": exchanged.status, "甲再次换件": 409, "接读词": paired3.reading,
            }

            # 停机重开：两桌凭本地库复领实交回件与接读词。
            with lab.reopen_desk("A") as desk_a:
                reopened = desk_a.get("/desk/r3")
                require_equal("重开甲桌", reopened.status, 200)
                require(reopened.papers, "重开甲桌应见许可")
            with lab.reopen_issuer() as issuer:
                fixed = issuer.get("/pairing/r3")
                require_equal("重开签发台扣留结果", (fixed.status, fixed.reading), (200, "停"))
            # 旧许可文件重投不能恢复已作废纸的实交资格。
            with lab.reopen_desk("A") as desk_a:
                desk_a.send("/desk/r3/receive", {"packet": fa3})
                require_equal("重投旧许可不能复活", desk_a.send(
                    "/desk/r3/hand", {"permit": _permit_of(fa3)}).status, 409)
            results["reopen"] = {
                "甲桌可复领": True, "签发台接读词": "停", "重投旧许可实交": 409,
            }

            # 轮四：迟回件的放行与拒发。
            #  4a 迟到的实交回件把甲确定在旧纸「起」，乙只接「停」照旧拒发。
            #  4b 迟到的作废回件消除甲的旧纸可能，乙只接「停」随之放行。
            four_a = Round(lab, "r4")
            a4 = four_a.issue("A", old, sentence, start)
            fa4 = a4.permit_file()
            four_a.deliver("A", fa4)
            held4 = four_a.act("A", _permit_of(fa4), "hand")
            require_equal("r4a 实交回件扣手", held4.status, 201)
            before4a = four_a.issue("B", new, sentence, stop)
            require_equal("r4a 回件未到乙只接停拒发", before4a.status, 409)
            late_hand = four_a.receive_receipt(held4.receipt_file())
            require_equal("r4a 迟到实交回件到达", late_hand.status, 201)
            after4a = four_a.issue("B", new, sentence, stop)
            require_equal("r4a 迟到实交回件后仍拒发", after4a.status, 409)
            both4a = four_a.issue("B", new, sentence, [start, stop])
            require_equal("r4a 乙接两词可发", both4a.status, 201)

            four_b = Round(lab, "r4b")
            a4b = four_b.issue("A", old, sentence, start)
            fa4b = a4b.permit_file()
            four_b.deliver("A", fa4b)
            voided4b = four_b.act("A", _permit_of(fa4b), "void")
            require_equal("r4b 作废回件扣手", voided4b.status, 201)
            before4b = four_b.issue("B", new, sentence, stop)
            require_equal("r4b 回件未到仍按可能纸拒发", before4b.status, 409)
            late_void = four_b.receive_receipt(voided4b.receipt_file())
            require_equal("r4b 迟到作废回件到达", late_void.status, 201)
            after4b = four_b.issue("B", new, sentence, stop)
            require_equal("r4b 迟到作废回件后放行", after4b.status, 201)
            results["r4"] = {
                "迟到实交回件乙只接停": after4a.status,
                "迟到实交回件乙接两词": both4a.status,
                "迟到作废回件前乙只接停": before4b.status,
                "迟到作废回件后乙只接停": after4b.status,
            }
    return results


def demonstrate():
    results = scenario()
    print("PAIR_SCENARIO " + json.dumps({
        "case": "PAIR-READING",
        "results": results,
        "oracle": "按 PAIR-READING.md 与 pair_fixture 固定印样手算：旧纸「起」、新纸同句「起」「停」，"
                  "乙只接「停」在甲旧纸仍可能交时拒发，作废后放行；换件后新旧纸均与乙相容。",
    }, ensure_ascii=False))


if __name__ == "__main__":
    demonstrate()
