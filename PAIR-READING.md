# 双桌领读办理约定

签发台沿用校样台的签样库。甲、乙桌分别用自己的库。照 README 启动签发台，新增的桌端启动方式沿用 `python3 -B -m proof.pages serve --db A.sqlite3 --port 8001 --desk A`，乙桌使用另一库、端口及 `--desk B`。文件由工作坊人员搬运。签发台停止时，两桌凭已收到的文件各自办理。

## 选纸和签发

签发台首页可进入领读轮。轮号沿用册号的字符约定，甲乙在表单中分别写作 `A`、`B`。同一轮可由任一桌先领。候选用 `edition`、`sentence`、`notes` 指定签样号、原句次号和补注原单号。多个原单号以英文逗号分隔。按签样当时的正式落点取句内补注。选词用签样保存的完整补注原文。同文的两个原句次仍分别办理，句间补注不能拿来当句内词。

- `GET /pairing/{round}` 显示办理入口、本轮许可和结对情况。
- `GET /pairing/{round}/preview` 用 `desk`、`edition`、`sentence`、`notes` 审看候选。页面展示固定印样、所选原句次与词，并带同一选择的签发表单。
- `POST /pairing/{round}/issue` 接收同样四个字段。成功后在回页取得可保存的许可文件。拒发时返回 409，列出造成搭配冲突的对桌纸张及其签样和选词。

签发端按已知的实交和所有仍可能实交的纸核对。即使许可从未下载，或领取它的桌尚未回件，签发也要计入该许可。换件可以分步办理。页面提供所采用的换件入口。作废回件只消除对应许可的可能性，实交回件使该桌本轮用纸确定。收不到回件时，仍与对桌所有可能纸张相容的申请可照常办理。

## 交纸和回件

- `GET /desk/{round}` 显示本桌该轮许可、可办动作及已办回件。`POST /desk/{round}/receive` 把许可文件内容作为 `packet` 提交。
- `POST /desk/{round}/hand` 和 `POST /desk/{round}/void` 以 `permit` 提交许可号，分别办理实交与作废未交。有效处置的回页可保存回件。重投相同处置复领已办回件，互斥处置返回 409。迟到的文件须遵守原处置和本桌每轮的实交限制。
- `POST /pairing/{round}/receipt` 把回件内容作为 `packet` 交回签发台。`POST /pairing/{round}/pair` 核对两张实交纸并结对。`GET /pairing/{round}` 可查固定结果，含两张实交纸各自的签样号、原句次、所选词和许可号，以及本轮接读词。

沿用原网页的 UTF-8 表单编码。搬运件是 UTF-8 JSON 对象。许可带 `round`、`desk`、`permit`、`edition` 及独立桌端查阅固定纸样所需的内容。回件带 `round`、`desk`、`permit`、`edition` 和 `disposition`，其中 `handed` 表示已实交，`void` 表示作废未交。`permit` 是随原件搬运的字符串。错轮、错桌、未知或与原件不符的回件无效。重复收到同一回件不改变办理结果。

## 样例和核验

`python3 -B pair_fixture.py seed issuer.sqlite3` 在新库通过原网页入口建立两份固定印样并输出各编号。`old_edition` 载有第一句的「起」。`new_edition` 在同一原句次同时载有「起」「停」，还在句间和第二个同文句各留一个「停」。使用输出的 `sentence` 和 `start_note` 为甲选择旧纸。甲的替代纸用 `new_edition` 的 `stop_note`。乙以 `new_edition` 选择只接「停」或能接「起、停」的纸。用 `gap_note` 或 `other_note` 给第一句选词须退回。

甲旧纸已签却尚未下载，或已交而回件扣在手上时，乙只接「停」应被拒，乙能接两词可获发。各用一轮分别办理甲旧纸离线实交、离线作废。实交后只能拿旧纸结对，作废后可换「停」并与乙的「停」结对。重开后重复提交原处置可领回原回件，重送旧许可不能让已作废的纸重新实交。收到两桌实交回件以前不能结对。换件验证按页面支持的方式办理。

`pair_fixture.py` 的 `lab_paths` 分配三个库路径。`station` 可独立启停任一网页站点并返回原浏览器夹具。把下载内容交给 `hold_file` 保存，在选择的时间用 `deliver_file` 投递到表单，可以扣留和调换到件顺序。

`.pointwise-runtime.json` 给出校样台的网页启动、就绪页及当前样例演示。沿用版本 1 的 `web` 清单，`setup` 存放准备命令数组，启动和就绪使用 `start` 与 `readiness_path`。启动沿用 `${POINTWISE_HOST}` 和 `${POINTWISE_PORT}`，只绑定 `127.0.0.1`。把实际双桌办理的核验和演示接到 `verify`、`demo` 命令数组，核验失败须以非零状态退出。原 `python3 -B check_project.py` 回归和 `python3 -B workshop_demo.py` 可照常运行。
