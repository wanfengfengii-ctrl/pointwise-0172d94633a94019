from contextlib import ExitStack
import json

from draft.sample import initialize_sample
from pairing.rules import paper_from_row
from tests.http_fixture import WorkshopCase, station


class PairingCase(WorkshopCase):
    """在三库分离的签发台/甲桌/乙桌环境中办理领读轮。"""

    def setUp(self):
        super().setUp()
        # self.workshop 是签发台库；再用同一临时目录建两桌库。
        from pathlib import Path
        directory = Path(self.workshop.database).parent
        self.paths = {name: directory / f"pair-{name}.sqlite3" for name in ("A", "B")}
        with self.workshop.connect() as conn:
            initialize_sample(conn)
        self.sample = make_pair_sample(self.browser)
        self._stack = ExitStack()
        self.A = self._stack.enter_context(station(self.paths["A"], desk="A"))
        self.B = self._stack.enter_context(station(self.paths["B"], desk="B"))

    def tearDown(self):
        self._stack.close()
        super().tearDown()

    def preview(self, round, desk, edition, sentence, notes):
        notes = ",".join(str(value) for value in _as_list(notes))
        return self.browser.get(
            f"/pairing/{round}/preview?desk={desk}&edition={edition}&sentence={sentence}&notes={notes}")

    def issue(self, round, desk, edition, sentence, notes):
        return self.browser.post(self.preview(round, desk, edition, sentence, notes), "issue")

    def deliver(self, name, round, permit_file):
        browser = self.A if name == "A" else self.B
        return browser.send(f"/desk/{round}/receive", {"packet": permit_file})

    def act(self, name, round, permit, action):
        browser = self.A if name == "A" else self.B
        return browser.send(f"/desk/{round}/{action}", {"permit": permit})

    def to_issuer(self, round, packet):
        return self.browser.send(f"/pairing/{round}/receipt", {"packet": packet})

    def pair(self, round):
        return self.browser.send(f"/pairing/{round}/pair", {})


def _as_list(value):
    return list(value) if isinstance(value, (list, tuple)) else [value]


def make_pair_sample(browser):
    """沿用签发台的样例节签出旧纸「起」、新纸同句「起」「停」。"""
    page = browser.post(browser.get("/"), "intake", manual="pair-lab", section="guide",
                        text="请接着读\n请接着读")
    if page.status != 201:
        raise AssertionError(f"导入: {page.status}")
    sentence, same_text = [entry.number for entry in page.sentences]

    def annotate(view, choice, text):
        result = browser.post(view, "annotate", choice=choice, text=text)
        if result.status != 201:
            raise AssertionError(f"补注: {result.status}")
        return result, result.receipt[1]

    def seal(view):
        result = browser.post(view, "seal")
        if result.status != 201:
            raise AssertionError(f"签样: {result.status}")
        return result.receipt[1]

    page, start = annotate(page, page.sentence(1), "起")
    old = seal(page)
    page, stop = annotate(page, page.sentence(1), "停")
    page, near = annotate(page, page.gap(1), "停")
    page, other = annotate(page, page.sentence(2), "停")
    new = seal(page)
    return {"old_edition": old, "new_edition": new, "sentence": sentence,
            "same_text_sentence": same_text, "start_note": start, "stop_note": stop,
            "gap_note": near, "other_note": other}


def permit_of(page):
    return json.loads(page.permit_file())["permit"]


def all_papers(conn, round):
    return [paper_from_row(row) for row in conn.execute(
        'SELECT * FROM pairing_permits WHERE round = ? ORDER BY id', (round,))]
