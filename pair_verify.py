"""运行清单的核验入口：实际双桌办理核验 + 原回归。"""
import sys

from pairing.flow import scenario


def main():
    # 1) 实际双桌办理：放行、拒发、迟回件、离线实交/作废、换件、结对、重开。
    results = scenario()
    print("PAIR_VERIFY " + str(sorted(results)))

    # 2) 原回归：普通签样与全部 unittest（含新增领读用例）。
    import check_project
    return check_project.main()


if __name__ == "__main__":
    sys.exit(main())
