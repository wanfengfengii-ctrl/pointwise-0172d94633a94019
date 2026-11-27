"""领读轮网页：签发台页面与桌端页面。"""
from html import escape
from urllib.parse import parse_qs

from edition.payload import payload_from_data
from draft.sections import NotFound
from edition.readback import SealedEdition
from edition.printview import render_print_view
from pairing import desk as desk_service
from pairing import issuer as issuer_service
from pairing.rules import Paper, parse_desk, parse_note_ids, parse_round
from proof.layout import document


DESK_LABELS = {'A': '甲桌', 'B': '乙桌'}


def _number(text: str, label: str) -> int:
    if not isinstance(text, str) or not text.isascii() or not text.isdecimal() or len(text) > 19:
        raise ValueError(f'{label}须为有效正整数')
    value = int(text)
    if not 0 < value <= 2**63 - 1:
        raise ValueError(f'{label}须为有效正整数')
    return value


def _paper_summary(paper: Paper, status: str = '') -> str:
    words = '、'.join(f'「{word}」' for word in paper.words)
    line = (
        f'<li class="paper" data-permit="{escape(paper.permit)}" data-desk="{paper.desk}" '
        f'data-edition="{paper.edition}" data-sentence="{paper.sentence}" '
        f'data-words="{escape(",".join(paper.words))}">'
        f'{DESK_LABELS.get(paper.desk, paper.desk)} · <span class="words">{escape(words)}</span> · '
        f'印样 {paper.edition} · 原句次 {paper.sentence} · 补注原单 '
        f'{",".join(str(number) for number in paper.notes)} · 许可 <code>{escape(paper.permit)}</code>'
    )
    if status:
        line += f' · <strong>{escape(status)}</strong>'
    return line + '</li>'


def _download(path: str, kind: str, label: str) -> str:
    return f'<a data-download="{escape(kind)}" href="{escape(path)}" download>{escape(label)}</a>'


def _file_block(name: str, path: str, kind: str, text: str, label: str) -> str:
    return (
        f'<section class="file"><h2>{escape(label)}</h2>'
        f'<p>{_download(path, kind, "下载" + label)}</p>'
        f'<pre id="{escape(name)}" data-file="{escape(kind)}">{escape(text)}</pre></section>'
    )


def _print_block(paper: Paper) -> str:
    edition = SealedEdition(paper.edition, payload_from_data(paper.payload))
    return (
        '<section class="printout"><h2>固定印样</h2>'
        '<div id="print-view">' + render_print_view(edition, print_page=True) + '</div>'
        '</section>'
    )


def render_pairing_index(rounds: list[str]) -> str:
    if rounds:
        body = '<ul>' + ''.join(
            f'<li><a href="/pairing/{escape(round)}">领读轮 {escape(round)}</a></li>' for round in rounds
        ) + '</ul>'
    else:
        body = '<p>还没有领取记录。直接打开 <code>/pairing/轮号</code> 开始一轮。</p>'
    return document('领读轮', '<nav><a href="/">手册各节</a></nav><h1>领读轮</h1>' + body)


def render_entry_form(round: str, desk: str | None = None) -> str:
    selected_a = ' selected' if desk == 'A' else ''
    selected_b = ' selected' if desk == 'B' else ''
    fields = (
        '<label>桌号<select name="desk" required>'
        f'<option value="A"{selected_a}>甲桌 A</option><option value="B"{selected_b}>乙桌 B</option></select></label>'
        '<label>签样号<input name="edition" inputmode="numeric" required></label>'
        '<label>原句次号<input name="sentence" inputmode="numeric" required></label>'
        '<label>补注原单号（多个以英文逗号分隔）<input name="notes" required></label>'
    )
    return (
        f'<form id="preview" method="get" action="/pairing/{escape(round)}/preview">'
        f'{fields}<button type="submit">审看候选</button></form>'
    )


def render_exchange_form(round: str, desk: str) -> str:
    """换件入口：以本桌名义改选另一份候选纸。每桌每轮可换一次。"""
    fields = (
        f'<input type="hidden" name="desk" value="{escape(desk)}">'
        '<label>签样号<input name="edition" inputmode="numeric" required></label>'
        '<label>原句次号<input name="sentence" inputmode="numeric" required></label>'
        '<label>补注原单号（多个以英文逗号分隔）<input name="notes" required></label>'
    )
    return (
        f'<form id="exchange-{escape(desk)}" method="get" action="/pairing/{escape(round)}/preview">'
        f'{fields}<button type="submit">为{DESK_LABELS[desk]}换件</button></form>'
    )


def _issuer_receipts(conn, round: str) -> dict:
    rows = conn.execute(
        'SELECT permit, disposition FROM pairing_receipts WHERE round = ?', (round,),
    ).fetchall()
    return {row['permit']: row['disposition'] for row in rows}


def _render_pair_result(pair: dict) -> str:
    papers = pair['papers']
    lines = []
    for desk in ('A', 'B'):
        data = papers[desk]
        words = '、'.join(f'「{word}」' for word in data['words'])
        lines.append(
            f'<li data-pair-desk="{desk}" data-edition="{data["edition"]}" '
            f'data-sentence="{data["sentence"]}" data-permit="{escape(data["permit"])}" '
            f'data-words="{escape(",".join(data["words"]))}">'
            f'{DESK_LABELS[desk]} · 印样 {data["edition"]} · 原句次 {data["sentence"]} · '
            f'所选词 {escape(words)} · 许可 <code>{escape(data["permit"])}</code></li>'
        )
    return (
        f'<p id="paired" data-round="{escape(pair["round"])}">本轮已结对。</p>'
        f'<p>接读词：<span class="words" data-reading="{escape(pair["reading"])}">'
        f'{escape(pair["reading"])}</span></p><ul>' + ''.join(lines) + '</ul>'
    )


def render_round(conn, round: str) -> str:
    round = parse_round(round)
    receipts = _issuer_receipts(conn, round)
    items = []
    for row in conn.execute(
        'SELECT * FROM pairing_permits WHERE round = ? ORDER BY desk, id', (round,),
    ):
        paper = issuer_service.paper_from_row(row)
        disposition = receipts.get(paper.permit)
        status = {'handed': '已实交', 'void': '已作废'}.get(disposition, '许可未回件')
        items.append(_paper_summary(paper, status))
    permit_list = '<ul>' + ''.join(items) + '</ul>' if items else '<p>本轮还没有许可。</p>'
    pair = issuer_service.paired_result(conn, round)
    pair_block = _render_pair_result(pair) if pair is not None else (
        '<p>两桌实交回件齐全且相容后可结对。</p>'
        f'<form id="pair" method="post" action="/pairing/{escape(round)}/pair">'
        '<button type="submit">核对并结对</button></form>'
    )
    receipt_form = (
        f'<form id="receipt" method="post" action="/pairing/{escape(round)}/receipt">'
        '<label>回件内容（UTF-8 JSON）<textarea name="packet" rows="4" required></textarea></label>'
        '<button type="submit">交回回件</button></form>'
    )
    exchange = (
        '<section><h2>换件</h2>'
        '<p>每桌每轮可换一次。换件可分步办理：先在本轮登记新候选，再按新候选领取许可。</p>'
        + render_exchange_form(round, 'A') + render_exchange_form(round, 'B') + '</section>'
    )
    return document(
        f'领读轮 {round}',
        f'<nav><a href="/">手册各节</a><a href="/pairing">领读轮目录</a></nav>'
        f'<h1>领读轮 {escape(round)}</h1>'
        '<section><h2>办理入口</h2>' + render_entry_form(round) + '</section>'
        + exchange
        + '<section><h2>本轮许可</h2>' + permit_list + '</section>'
        '<section><h2>交回件</h2>' + receipt_form + '</section>'
        '<section><h2>结对</h2>' + pair_block + '</section>',
    )


def preview_fields(query: str) -> dict:
    values = parse_qs(query, keep_blank_values=True)
    expected = ('desk', 'edition', 'sentence', 'notes')
    if set(values) != set(expected) or any(len(entries) != 1 for entries in values.values()):
        raise ValueError('审看字段缺失、重复或无法识别')
    return {name: entries[0] for name, entries in values.items()}


def _candidate(conn, round: str, fields: dict) -> tuple[str, int, int, tuple[int, ...], Paper]:
    desk = parse_desk(fields['desk'])
    edition = _number(fields['edition'], '签样号')
    sentence = _number(fields['sentence'], '原句次号')
    notes = parse_note_ids(fields['notes'])
    paper = issuer_service.select_candidate(
        conn, round=round, desk=desk, edition=edition, sentence=sentence, note_ids=notes,
    )
    return desk, edition, sentence, notes, paper


def render_preview(conn, round: str, query: str) -> str:
    round = parse_round(round)
    desk, edition, sentence, notes, paper = _candidate(conn, round, preview_fields(query))
    words = '、'.join(f'「{word}」' for word in paper.words)
    sentence_text = ''
    for entry in payload_from_data(paper.payload).sentences:
        if entry.id == sentence:
            sentence_text = entry.text
    form = (
        f'<form id="issue" method="post" action="/pairing/{escape(round)}/issue">'
        f'<input type="hidden" name="desk" value="{escape(desk)}">'
        f'<input type="hidden" name="edition" value="{edition}">'
        f'<input type="hidden" name="sentence" value="{sentence}">'
        f'<input type="hidden" name="notes" value="{escape(",".join(str(n) for n in notes))}">'
        '<button type="submit">按此候选签发许可</button></form>'
    )
    return document(
        f'审看候选 · 领读轮 {round}',
        f'<nav><a href="/pairing/{escape(round)}">返回领读轮</a></nav>'
        '<h1>审看候选</h1>'
        f'<p data-desk="{escape(desk)}">桌号：{DESK_LABELS[desk]}</p>'
        f'<p>所选原句次：<span data-sentence="{sentence}">{sentence} · '
        f'{escape(sentence_text)}</span></p>'
        f'<p>所选词：<span class="words" data-words="{escape(",".join(paper.words))}">'
        f'{escape(words)}</span></p>'
        + _print_block(paper)
        + '<section><h2>签发</h2>' + form + '</section>',
    )


def render_issue_result(round: str, paper: Paper) -> str:
    path = f'/pairing/{escape(round)}/permits/{escape(paper.permit)}'
    return document(
        f'许可已签发 · 领读轮 {round}',
        f'<nav><a href="/pairing/{escape(round)}">返回领读轮</a></nav>'
        '<h1>许可已签发</h1>'
        f'<p id="receipt" data-result="issued" data-number="{paper.edition}">'
        f'领读轮 {escape(round)} · 许可 <code>{escape(paper.permit)}</code> 已签发。</p>'
        + '<ul>' + _paper_summary(paper) + '</ul>'
        + _file_block('permit-file', path, 'permit', paper.file_text(), '许可文件')
        + '<p>登记许可即计入对桌核对，无需先下载。</p>',
    )


def render_permit_file(paper: Paper) -> str:
    return paper.file_text()


def render_conflict(round: str, conflicts: list[Paper], message: str) -> str:
    items = ''.join(_paper_summary(paper, '对桌仍可能交出') for paper in conflicts)
    return document(
        f'拒发 · 领读轮 {round}',
        f'<nav><a href="/pairing/{escape(round)}">返回领读轮</a></nav>'
        f'<h1>拒发</h1><p>{escape(message)}</p>'
        '<p class="conflicts">下列对桌纸张造成搭配冲突：</p><ul>' + items + '</ul>'
        '<p>未发放新许可。可改用相容的选纸，或先办理对桌的回件。</p>',
    )


def render_issuer_receipt(round: str, result: dict) -> str:
    paper = result['paper']
    label = '已实交' if result['disposition'] == 'handed' else '已作废未交'
    extra = '（重复收到同一回件，办理结果不变）' if result['duplicate'] else ''
    path = f'/pairing/{escape(round)}/permits/{escape(paper.permit)}'
    return document(
        f'回件已收 · 领读轮 {round}',
        f'<nav><a href="/pairing/{escape(round)}">返回领读轮</a></nav><h1>回件已收</h1>'
        f'<p id="receipt" data-result="received" data-number="{paper.edition}">'
        f'许可 <code>{escape(paper.permit)}</code> {label}。{extra}</p>'
        + '<ul>' + _paper_summary(paper, label) + '</ul>'
        + f'<p>{_download(path, "permit", "下载许可文件")}</p>',
    )


def render_pair_success(round: str, pair: dict) -> str:
    return document(
        f'已结对 · 领读轮 {round}',
        f'<nav><a href="/pairing/{escape(round)}">返回领读轮</a></nav><h1>已结对</h1>'
        + _render_pair_result(pair),
    )


def _desk_actions(round: str, paper: Paper, entry: dict | None) -> str:
    links = f'<p>{_download(f"/desk/{escape(round)}/permits/{escape(paper.permit)}", "paper", "查阅固定纸样")}</p>'
    if entry is None:
        return links + (
            f'<form id="hand-{escape(paper.permit)}" method="post" action="/desk/{escape(round)}/hand">'
            f'<input type="hidden" name="permit" value="{escape(paper.permit)}">'
            '<button type="submit">实交</button></form>'
            f'<form id="void-{escape(paper.permit)}" method="post" action="/desk/{escape(round)}/void">'
            f'<input type="hidden" name="permit" value="{escape(paper.permit)}">'
            '<button type="submit">作废未交</button></form>'
        )
    return links + (
        f'<p>{_download(f"/desk/{escape(round)}/receipts/{escape(paper.permit)}", "receipt", "下载回件")}</p>'
    )


def render_desk(conn, round: str, desk: str) -> str:
    round = parse_round(round)
    desk = parse_desk(desk)
    receipts = {entry['paper'].permit: entry for entry in desk_service.list_receipts(conn, round)}
    items = []
    for paper in desk_service.list_permits(conn, round):
        if paper.desk != desk:
            continue
        entry = receipts.get(paper.permit)
        status = '未办理' if entry is None else (
            '已实交' if entry['disposition'] == 'handed' else '已作废未交')
        items.append(
            _paper_summary(paper, status)
            + '<li class="actions">' + _desk_actions(round, paper, entry) + '</li>'
        )
    listing = '<ul>' + ''.join(items) + '</ul>' if items else '<p>本桌本轮还没有许可文件。</p>'
    form = (
        f'<form id="receive" method="post" action="/desk/{escape(round)}/receive">'
        '<label>许可文件内容（UTF-8 JSON）<textarea name="packet" rows="4" required></textarea></label>'
        '<button type="submit">登记许可文件</button></form>'
    )
    return document(
        f'{DESK_LABELS[desk]}端 · 领读轮 {round}',
        f'<nav><a href="/desk/{escape(round)}">刷新本页</a></nav>'
        f'<h1>{DESK_LABELS[desk]}端 · 领读轮 {escape(round)}</h1>'
        '<section><h2>登记许可</h2>' + form + '</section>'
        '<section><h2>本桌许可与回件</h2>' + listing + '</section>',
    )


def render_desk_paper(conn, round: str, desk: str, permit: str) -> str:
    round = parse_round(round)
    desk = parse_desk(desk)
    paper = desk_service.find_permit(conn, round, permit)
    if paper.desk != desk:
        raise NotFound('本桌没有该许可')
    return document(
        f'固定纸样 · 领读轮 {round}',
        f'<nav><a href="/desk/{escape(round)}">返回桌端</a></nav><h1>固定纸样</h1>'
        '<ul>' + _paper_summary(paper) + '</ul>' + _print_block(paper),
    )


def render_desk_receipt(conn, round: str, desk: str, permit: str) -> str:
    round = parse_round(round)
    desk = parse_desk(desk)
    entry = desk_service.receipt_for(conn, round, permit)
    if entry['paper'].desk != desk:
        raise NotFound('本桌没有该回件')
    return entry['body']


def render_desk_received(round: str, paper: Paper) -> str:
    return document(
        f'许可已登记 · 领读轮 {round}',
        f'<nav><a href="/desk/{escape(round)}">返回桌端</a></nav><h1>许可已登记</h1>'
        f'<p id="receipt" data-result="received" data-number="{paper.edition}">'
        f'许可 <code>{escape(paper.permit)}</code> 已登记。</p>'
        '<ul>' + _paper_summary(paper, '未办理') + '</ul>'
        f'<p>{_download(f"/desk/{escape(round)}/permits/{escape(paper.permit)}", "paper", "查阅固定纸样")}</p>',
    )


def render_desk_disposition(round: str, result: dict) -> str:
    paper = result['paper']
    label = '已实交' if result['disposition'] == 'handed' else '已作废未交'
    extra = '（重复提交同一处置，复领原回件）' if result['duplicate'] else ''
    path = f'/desk/{escape(round)}/receipts/{escape(paper.permit)}'
    return document(
        f'已办理 · 领读轮 {round}',
        f'<nav><a href="/desk/{escape(round)}">返回桌端</a></nav><h1>已办理</h1>'
        f'<p id="receipt" data-result="received" data-number="{paper.edition}">'
        f'许可 <code>{escape(paper.permit)}</code> {label}。{extra}</p>'
        + '<ul>' + _paper_summary(paper, label) + '</ul>'
        + _file_block('receipt-file', path, 'receipt', result['body'], '回件'),
    )
