"""桌端：在签发台停机时凭许可文件交纸或作废未交，并按轮号复领回件。"""
import json
import sqlite3

from draft.sections import Conflict, NotFound
from pairing.rules import (
    Paper, decode_permit_packet, parse_desk, parse_round, receipt_text,
)
from revision.commit import write_transaction


def _permit_row(conn: sqlite3.Connection, permit: str) -> sqlite3.Row:
    row = conn.execute('SELECT * FROM desk_permits WHERE permit = ?', (permit,)).fetchone()
    if row is None:
        raise NotFound('本桌没有该许可文件')
    return row


def _paper(row: sqlite3.Row) -> Paper:
    return Paper(
        row['permit'], row['round'], row['desk'], row['edition'], row['sentence'],
        tuple(json.loads(row['note_ids'])), tuple(json.loads(row['words'])),
        row['manual'], row['section'], json.loads(row['payload']),
    )


def _local_receipt(conn: sqlite3.Connection, permit: str) -> sqlite3.Row | None:
    return conn.execute('SELECT * FROM desk_receipts WHERE permit = ?', (permit,)).fetchone()


def list_permits(conn: sqlite3.Connection, round: str) -> list[Paper]:
    rows = conn.execute(
        'SELECT * FROM desk_permits WHERE round = ? ORDER BY rowid', (round,),
    ).fetchall()
    return [_paper(row) for row in rows]


def list_receipts(conn: sqlite3.Connection, round: str) -> list[dict]:
    rows = conn.execute(
        'SELECT * FROM desk_receipts WHERE round = ? ORDER BY rowid', (round,),
    ).fetchall()
    result = []
    for row in rows:
        permit = _permit_row(conn, row['permit'])
        result.append({'disposition': row['disposition'], 'body': row['body'],
                       'paper': _paper(permit)})
    return result


def receive_permit(conn: sqlite3.Connection, round: str, desk: str, packet: str) -> Paper:
    round = parse_round(round)
    desk = parse_desk(desk)
    data = decode_permit_packet(packet)
    if data['round'] != round:
        raise ValueError('许可文件的轮号与本轮不符')
    if data['desk'] != desk:
        raise ValueError('许可文件属于另一桌')
    paper = Paper(
        data['permit'], data['round'], data['desk'], data['edition'], data['sentence'],
        data['notes'], tuple(data['words']), data['manual'], data['section'], data['payload'],
    )
    with write_transaction(conn):
        existing = conn.execute(
            'SELECT * FROM desk_permits WHERE permit = ?', (paper.permit,),
        ).fetchone()
        if existing is None:
            conn.execute(
                '''INSERT INTO desk_permits(
                       permit, round, desk, edition, sentence, note_ids, words,
                       manual, section, payload, file)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)''',
                (
                    paper.permit, paper.round, paper.desk, paper.edition, paper.sentence,
                    json.dumps(list(paper.notes)), json.dumps(list(paper.words), ensure_ascii=False),
                    paper.manual, paper.section,
                    json.dumps(paper.payload, ensure_ascii=False), paper.file_text(),
                ),
            )
        else:
            if existing['file'] != paper.file_text():
                raise Conflict('该许可号已领取另一份文件，不能用新文件覆盖')
    return paper


def apply_disposition(conn: sqlite3.Connection, round: str, desk: str, permit: str, disposition: str) -> dict:
    round = parse_round(round)
    desk = parse_desk(desk)
    if disposition not in ('handed', 'void'):
        raise ValueError('处置须为实交或作废')
    if not isinstance(permit, str) or not permit:
        raise ValueError('许可号无效')
    with write_transaction(conn):
        row = _permit_row(conn, permit)
        if row['round'] != round:
            raise ValueError('许可不属于本轮')
        if row['desk'] != desk:
            raise ValueError('许可不属于本桌')
        existing = _local_receipt(conn, permit)
        if existing is not None:
            if existing['disposition'] == disposition:
                return {'duplicate': True, 'disposition': disposition,
                        'paper': _paper(row), 'body': existing['body']}
            raise Conflict('该许可已按另一种处置办理，不能互斥改办')
        if disposition == 'handed':
            handed = conn.execute(
                "SELECT 1 FROM desk_receipts WHERE round = ? AND disposition = 'handed' LIMIT 1",
                (round,),
            ).fetchone()
            if handed is not None:
                raise Conflict('本桌本轮最多实交一张')
        paper = _paper(row)
        body = receipt_text(paper, disposition)
        conn.execute(
            '''INSERT INTO desk_receipts(permit, round, desk, edition, disposition, body)
               VALUES (?, ?, ?, ?, ?, ?)''',
            (permit, round, desk, paper.edition, disposition, body),
        )
    return {'duplicate': False, 'disposition': disposition, 'paper': paper, 'body': body}


def receipt_for(conn: sqlite3.Connection, round: str, permit: str) -> dict:
    round = parse_round(round)
    row = _local_receipt(conn, permit)
    if row is None:
        raise NotFound('本桌尚未办理该许可')
    if row['round'] != round:
        raise NotFound('该回件不属于本轮')
    return {'disposition': row['disposition'], 'body': row['body'],
            'paper': _paper(_permit_row(conn, permit))}


def find_permit(conn: sqlite3.Connection, round: str, permit: str) -> Paper:
    round = parse_round(round)
    row = _permit_row(conn, permit)
    if row['round'] != round:
        raise NotFound('本桌本轮没有该许可')
    return _paper(row)
