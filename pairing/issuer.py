"""签发台：按签样选纸、发放许可、收回件并按处置更新资格、结对。"""
from dataclasses import replace
import json
import secrets
import sqlite3

from draft.sections import Conflict, NotFound
from pairing.rules import (
    Paper, PairingConflict, compatible, decode_receipt_packet, other_desk, paper_from_row,
    parse_desk, parse_round, receipt_file, select_paper,
)
from revision.commit import write_transaction


_MAX_PERMITS_PER_DESK = 2


def _permit_row(conn: sqlite3.Connection, permit: str) -> sqlite3.Row:
    row = conn.execute('SELECT * FROM pairing_permits WHERE permit = ?', (permit,)).fetchone()
    if row is None:
        raise NotFound('找不到该许可')
    return row


def _handed_receipt(conn: sqlite3.Connection, round: str, desk: str) -> sqlite3.Row | None:
    return conn.execute(
        "SELECT * FROM pairing_receipts WHERE round = ? AND desk = ? AND disposition = 'handed' "
        'ORDER BY received_at, rowid LIMIT 1',
        (round, desk),
    ).fetchone()


def possible_papers(conn: sqlite3.Connection, round: str, desk: str) -> list[Paper]:
    """对桌仍可能交出的纸：已实交的以其为准，否则取所有未作废的许可（未下载、未回件都算）。"""
    handed = _handed_receipt(conn, round, desk)
    if handed is not None:
        return [paper_from_row(_permit_row(conn, handed['permit']))]
    rows = conn.execute(
        '''SELECT p.* FROM pairing_permits AS p
           WHERE p.round = ? AND p.desk = ?
             AND p.permit NOT IN (
                 SELECT permit FROM pairing_receipts WHERE disposition = 'void')
           ORDER BY p.id''',
        (round, desk),
    ).fetchall()
    return [paper_from_row(row) for row in rows]


def conflicts_for(conn: sqlite3.Connection, round: str, desk: str, candidate: Paper) -> list[Paper]:
    return [
        paper for paper in possible_papers(conn, round, other_desk(desk))
        if not compatible(candidate, paper)
    ]


def _new_permit(conn: sqlite3.Connection) -> str:
    while True:
        token = secrets.token_urlsafe(12)
        row = conn.execute('SELECT 1 FROM pairing_permits WHERE permit = ?', (token,)).fetchone()
        if row is None:
            return token


def select_candidate(
    conn: sqlite3.Connection, *, round: str, desk: str, edition: int, sentence: int,
    note_ids: tuple[int, ...],
) -> Paper:
    """按签样选纸并做字段核对，不登记、不核对对桌（供审看页使用）。"""
    round = parse_round(round)
    desk = parse_desk(desk)
    return select_paper(
        conn, round=round, desk=desk, edition=edition, sentence=sentence, note_ids=note_ids,
    )


def issue_permit(
    conn: sqlite3.Connection, round: str, desk: str, edition: int, sentence: int,
    note_ids: tuple[int, ...],
) -> Paper:
    round = parse_round(round)
    desk = parse_desk(desk)
    candidate = select_paper(
        conn, round=round, desk=desk, edition=edition, sentence=sentence, note_ids=note_ids,
    )
    with write_transaction(conn):
        if _handed_receipt(conn, round, desk) is not None:
            raise Conflict('本桌本轮已实交，用纸已经确定，不能再领')
        count = conn.execute(
            'SELECT COUNT(*) FROM pairing_permits WHERE round = ? AND desk = ?', (round, desk),
        ).fetchone()[0]
        if count >= _MAX_PERMITS_PER_DESK:
            raise Conflict('本桌本轮已换过一次纸，不能再换')
        conflicts = conflicts_for(conn, round, desk, candidate)
        if conflicts:
            raise PairingConflict('候选纸与对桌仍可能交出的纸不相容，已拒发。', conflicts)
        permit = _new_permit(conn)
        paper = replace(candidate, permit=permit)
        conn.execute(
            '''INSERT INTO pairing_permits(
                   permit, round, desk, edition, sentence, note_ids, words,
                   manual, section, payload, file)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)''',
            (
                permit, round, desk, paper.edition, paper.sentence,
                json.dumps(list(paper.notes)), json.dumps(list(paper.words), ensure_ascii=False),
                paper.manual, paper.section,
                json.dumps(paper.payload, ensure_ascii=False), paper.file_text(),
            ),
        )
    return paper


def receive_receipt(conn: sqlite3.Connection, round: str, packet: str) -> dict:
    round = parse_round(round)
    data = decode_receipt_packet(packet)
    if data['round'] != round:
        raise ValueError('回件轮号与办理轮不符')
    permit = data['permit']
    with write_transaction(conn):
        row = _permit_row(conn, permit)
        if row['round'] != round:
            raise ValueError('回件轮号与许可不符')
        if row['desk'] != data['desk']:
            raise ValueError('回件桌号与许可不符')
        if row['edition'] != data['edition']:
            raise ValueError('回件签样号与许可不符')
        existing = conn.execute(
            'SELECT * FROM pairing_receipts WHERE permit = ?', (permit,),
        ).fetchone()
        if existing is not None:
            if existing['disposition'] == data['disposition']:
                return {
                    'duplicate': True, 'disposition': existing['disposition'],
                    'paper': paper_from_row(row), 'body': existing['body'],
                }
            raise Conflict('该许可已有互斥处置，不能按新处置收回件')
        if data['disposition'] == 'handed':
            if _handed_receipt(conn, round, data['desk']) is not None:
                raise Conflict('本桌本轮最多实交一张，迟到的实交回件无法收回')
        paper = paper_from_row(row)
        body = json.dumps(receipt_file(paper, data['disposition']), ensure_ascii=False)
        conn.execute(
            '''INSERT INTO pairing_receipts(permit, round, desk, edition, disposition, body)
               VALUES (?, ?, ?, ?, ?, ?)''',
            (permit, round, data['desk'], data['edition'], data['disposition'], body),
        )
    return {'duplicate': False, 'disposition': data['disposition'], 'paper': paper, 'body': body}


def _pair_payload(first: Paper, second: Paper) -> dict:
    a, b = (first, second) if first.desk == 'A' else (second, first)
    return {
        'round': a.round,
        'manual': a.manual,
        'section': a.section,
        'sentence': a.sentence,
        'reading': a.words[0],
        'papers': {
            'A': {
                'permit': a.permit, 'edition': a.edition, 'sentence': a.sentence,
                'notes': list(a.notes), 'words': list(a.words),
            },
            'B': {
                'permit': b.permit, 'edition': b.edition, 'sentence': b.sentence,
                'notes': list(b.notes), 'words': list(b.words),
            },
        },
    }


def pair_round(conn: sqlite3.Connection, round: str) -> dict:
    round = parse_round(round)
    existing = conn.execute('SELECT payload FROM pairing_pairs WHERE round = ?', (round,)).fetchone()
    if existing is not None:
        return json.loads(existing['payload'])
    with write_transaction(conn):
        existing = conn.execute('SELECT payload FROM pairing_pairs WHERE round = ?', (round,)).fetchone()
        if existing is not None:
            return json.loads(existing['payload'])
        handed = {}
        for desk in ('A', 'B'):
            row = _handed_receipt(conn, round, desk)
            if row is None:
                raise Conflict('两桌实交回件不齐，不能结对')
            handed[desk] = paper_from_row(_permit_row(conn, row['permit']))
        first, second = handed['A'], handed['B']
        if not compatible(first, second):
            raise PairingConflict(
                '两桌实交纸的册节、原句次或接读词不相容，不能结对。', [first, second],
            )
        payload = _pair_payload(first, second)
        conn.execute(
            'INSERT INTO pairing_pairs(round, payload) VALUES (?, ?)',
            (round, json.dumps(payload, ensure_ascii=False)),
        )
    return payload


def paired_result(conn: sqlite3.Connection, round: str) -> dict | None:
    row = conn.execute('SELECT payload FROM pairing_pairs WHERE round = ?', (round,)).fetchone()
    return None if row is None else json.loads(row['payload'])


def find_paper(conn: sqlite3.Connection, round: str, permit: str) -> Paper:
    round = parse_round(round)
    row = _permit_row(conn, permit)
    if row['round'] != round:
        raise NotFound('本轮没有该许可')
    return paper_from_row(row)
