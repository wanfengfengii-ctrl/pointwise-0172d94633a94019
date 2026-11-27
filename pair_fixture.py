import argparse
from contextlib import closing
import json
from pathlib import Path
from tempfile import TemporaryDirectory

from draft.sample import initialize_sample
from proof.pages import WorkshopHTTPServer
from revision.commit import connect_database
from tests.http_fixture import station


class Lab:
    """签发台、甲桌、乙桌各用本地库的完整办理环境。"""

    def __init__(self, directory):
        self.paths = lab_paths(directory)
        self._stack = None
        self.issuer = None

    def __enter__(self):
        from contextlib import ExitStack
        self._stack = ExitStack()
        self.issuer = self._stack.enter_context(station(self.paths["issuer"]))
        self.sample = seed(self.paths["issuer"], browser=self.issuer)
        self.A = self._stack.enter_context(station(self.paths["A"], desk="A"))
        self.B = self._stack.enter_context(station(self.paths["B"], desk="B"))
        return self

    def __exit__(self, *details):
        self._stack.close()

    def reopen_desk(self, name):
        """在签发台停机后重新打开某一桌的库。"""
        return station(self.paths[name], desk=name)

    def reopen_issuer(self):
        return station(self.paths["issuer"])


def lab_paths(directory):
    return {name: Path(directory) / f"{name}.sqlite3" for name in ("issuer", "A", "B")}


def hold_file(path, contents):
    target = Path(path)
    target.write_bytes(contents.encode("utf-8"))
    return target


def deliver_file(browser, endpoint, path):
    return browser.send(endpoint, {"packet": Path(path).read_bytes().decode("utf-8")})


def require_equal(label, actual, expected):
    if actual != expected:
        raise AssertionError(f"{label}: expected {expected!r}, got {actual!r}")


def make_sample(browser):
    page = browser.post(browser.get("/"), "intake", manual="pair-lab", section="guide",
                        text="请接着读\n请接着读")
    require_equal("导入", page.status, 201)
    sentence, same_text = [entry.number for entry in page.sentences]
    if sentence == same_text:
        raise AssertionError("两次同文句应有独立编号")

    def annotate(view, choice, text):
        result = browser.post(view, "annotate", choice=choice, text=text)
        require_equal("补注", (result.status, result.receipt[0]), (201, "placed"))
        return result, result.receipt[1]

    def seal(view):
        result = browser.post(view, "seal")
        require_equal("签样", (result.status, result.receipt[0]), (201, "sealed"))
        return result.receipt[1]

    page, start = annotate(page, page.sentence(1), "起")
    old = seal(page)
    old_path = f"/editions/{old}/print"
    first_print = browser.get(old_path)
    page, stop = annotate(page, page.sentence(1), "停")
    page, near = annotate(page, page.gap(1), "停")
    page, other = annotate(page, page.sentence(2), "停")
    new = seal(page)
    new_print = browser.get(f"/editions/{new}/print")
    require_equal("两份打印页", (first_print.status, new_print.status), (200, 200))
    require_equal("旧印样原样领取", browser.get(old_path).html, first_print.html)
    require_equal("旧印样补注", [(note.number, note.text, note.attrs["data-target"])
                                for note in first_print.notes], [(start, "起", f"s:{sentence}")])
    require_equal("新印样补注", [(note.number, note.text, note.attrs["data-target"])
                                for note in new_print.notes],
                  [(start, "起", f"s:{sentence}"), (stop, "停", f"s:{sentence}"),
                   (near, "停", f"g:{sentence}:{same_text}"), (other, "停", f"s:{same_text}")])
    return {"old_edition": old, "new_edition": new, "sentence": sentence,
            "same_text_sentence": same_text, "start_note": start, "stop_note": stop,
            "gap_note": near, "other_note": other}


def seed(database, browser=None):
    if browser is None:
        with station(database) as open_browser:
            with closing(connect_database(database)) as conn:
                initialize_sample(conn)
            return make_sample(open_browser)
    with closing(connect_database(database)) as conn:
        initialize_sample(conn)
    return make_sample(browser)


def main():
    parser = argparse.ArgumentParser(description="双桌领读的固定印样样例")
    commands = parser.add_subparsers(dest="command", required=True)
    populate = commands.add_parser("seed", help="给新建的签发台库录入两份固定印样")
    populate.add_argument("database", type=Path)
    commands.add_parser("demo", help="实际办理甲乙两桌领读轮并核验放行与拒发")
    serve = commands.add_parser("serve", help="打开带领读样例的校样台")
    serve.add_argument("host", choices=["127.0.0.1"])
    serve.add_argument("port", type=int)
    args = parser.parse_args()
    if args.command == "seed":
        print(json.dumps(seed(args.database), ensure_ascii=False))
        return
    if args.command == "demo":
        from pairing.flow import demonstrate
        demonstrate()
        return
    with TemporaryDirectory(prefix="paired-reading-") as directory:
        database = lab_paths(directory)["issuer"]
        print("PAIR_SAMPLE " + json.dumps(seed(database), ensure_ascii=False), flush=True)
        if args.command == "serve":
            with WorkshopHTTPServer((args.host, args.port), database) as server:
                try:
                    server.serve_forever()
                except KeyboardInterrupt:
                    pass


if __name__ == "__main__":
    main()
