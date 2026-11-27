"""领读轮的共用规则：轮号、许可与回件文件、选词与相容核对。"""
from dataclasses import dataclass
import json
import re
import sqlite3

from draft.sections import Conflict, SectionKey
from edition.payload import payload_from_data, payload_to_data
from edition.readback import read_sealed_edition


DESKS = ('A', 'B')
DISPOSITIONS = ('handed', 'void')
_ROUND = re.compile(r'[A-Za-z0-9][A-Za-z0-9_-]{0,47}')
_REQUIRED_PERMIT = ('round', 'desk', 'permit', 'edition', 'sentence', 'notes', 'words',
                    'manual', 'section', 'payload')
_REQUIRED_RECEIPT = ('round', 'desk', 'permit', 'edition', 'disposition')


def parse_round(value: str) -> str:
    if not isinstance(value, str) or not _ROUND.fullmatch(value):
        raise ValueError('轮号须以字母或数字开头，最多 48 个 ASCII 字符')
    return value


def parse_desk(value: str) -> str:
    if value not in DESKS:
        raise ValueError('桌号须为 A 或 B')
    return value


def other_desk(desk: str) -> str:
    return 'B' if desk == 'A' else 'A'


@dataclass(frozen=True)
class Paper:
    permit: str
    round: str
    desk: str
    edition: int
    sentence: int
    notes: tuple[int, ...]
    words: tuple[str, ...]
    manual: str
    section: str
    payload: dict

    @property
    def key(self) -> SectionKey:
        return SectionKey(self.manual, self.section)

    def file(self) -> dict:
        return {
            'round': self.round, 'desk': self.desk, 'permit': self.permit,
            'edition': self.edition, 'sentence': self.sentence,
            'notes': list(self.notes), 'words': list(self.words),
            'manual': self.manual, 'section': self.section, 'payload': self.payload,
        }

    def file_text(self) -> str:
        return json.dumps(self.file(), ensure_ascii=False)


def paper_from_row(row) -> Paper:
    return Paper(
        row['permit'], row['round'], row['desk'], row['edition'], row['sentence'],
        tuple(json.loads(row['note_ids'])), tuple(json.loads(row['words'])),
        row['manual'], row['section'], json.loads(row['payload']),
    )


def compatible(first: Paper, second: Paper) -> bool:
    """两纸同节同一原句次，且甲所选的唯一接读词等于乙所选原文之一。"""
    if first.key != second.key:
        return False
    if first.sentence != second.sentence:
        return False
    a, b = (first, second) if first.desk == 'A' else (second, first)
    return bool(a.words) and a.words[0] in b.words


def _parse_int(value, label):
    if isinstance(value, bool):
        raise ValueError(f'{label}须为正整数')
    if isinstance(value, int):
        number = value
    elif isinstance(value, str) and value.isascii() and value.isdecimal() and len(value) <= 19:
        number = int(value)
    else:
        raise ValueError(f'{label}须为正整数')
    if not 0 < number <= 2**63 - 1:
        raise ValueError(f'{label}须为正整数')
    return number


def parse_note_ids(text: str) -> tuple[int, ...]:
    if not isinstance(text, str):
        raise ValueError('补注原单号须以逗号分隔')
    parts = [part.strip() for part in text.split(',')]
    if not parts or any(not part for part in parts):
        raise ValueError('补注原单号须以逗号分隔')
    numbers = tuple(_parse_int(part, '补注原单号') for part in parts)
    if len(set(numbers)) != len(numbers):
        raise ValueError('补注原单号不可重复')
    return numbers


def select_paper(
    conn: sqlite3.Connection, *, round: str, desk: str, edition: int, sentence: int,
    note_ids: tuple[int, ...],
) -> Paper:
    """按签样当时的正式落点取句内补注，并用完整补注原文作选词。"""
    desk = parse_desk(desk)
    if not note_ids:
        raise ValueError('请选择补注原单')
    if desk == 'A' and len(note_ids) != 1:
        raise ValueError('甲桌须选一条作接读词')
    sealed = read_sealed_edition(conn, edition)
    payload = sealed.payload
    sentence_ids = {entry.id for entry in payload.sentences}
    if sentence not in sentence_ids:
        raise ValueError('该原句次不属于所见印样')
    placed = {entry.origin.id: entry for entry in payload.placed}
    words = []
    for number in note_ids:
        entry = placed.get(number)
        if entry is None:
            raise ValueError('所选补注不属于该印样')
        if entry.target.token != f's:{sentence}':
            raise ValueError('所选补注不在该原句内')
        words.append(entry.origin.text)
    return Paper(
        '', round, desk, edition, sentence, note_ids, tuple(words),
        payload.key.manual, payload.key.section, payload_to_data(payload),
    )


def decode_permit_packet(body: str) -> dict:
    if not isinstance(body, str) or not body.strip():
        raise ValueError('许可文件不能为空')
    try:
        data = json.loads(body)
    except json.JSONDecodeError:
        raise ValueError('许可文件不是有效的 JSON') from None
    if not isinstance(data, dict):
        raise ValueError('许可文件须为 JSON 对象')
    missing = [name for name in _REQUIRED_PERMIT if name not in data]
    if missing:
        raise ValueError('许可文件缺少字段：' + '、'.join(missing))
    parse_round(data['round'])
    parse_desk(data['desk'])
    if not isinstance(data['permit'], str) or not data['permit']:
        raise ValueError('许可号无效')
    data['edition'] = _parse_int(data['edition'], '签样号')
    data['sentence'] = _parse_int(data['sentence'], '原句次号')
    if not isinstance(data['notes'], list) or not data['notes']:
        raise ValueError('补注原单号无效')
    data['notes'] = tuple(_parse_int(value, '补注原单号') for value in data['notes'])
    if not isinstance(data['words'], list) or not data['words'] or not all(
        isinstance(word, str) and word for word in data['words']
    ):
        raise ValueError('选词无效')
    if not isinstance(data['manual'], str) or not isinstance(data['section'], str):
        raise ValueError('册节编号无效')
    SectionKey(data['manual'], data['section'])
    if not isinstance(data['payload'], dict):
        raise ValueError('固定印样内容无效')
    payload = payload_from_data(data['payload'])
    if payload.key != SectionKey(data['manual'], data['section']):
        raise ValueError('许可的册节与印样不符')
    if len(data['notes']) != len(data['words']):
        raise ValueError('补注与选词数目不符')
    return data


def decode_receipt_packet(body: str) -> dict:
    if not isinstance(body, str) or not body.strip():
        raise ValueError('回件不能为空')
    try:
        data = json.loads(body)
    except json.JSONDecodeError:
        raise ValueError('回件不是有效的 JSON') from None
    if not isinstance(data, dict):
        raise ValueError('回件须为 JSON 对象')
    missing = [name for name in _REQUIRED_RECEIPT if name not in data]
    if missing:
        raise ValueError('回件缺少字段：' + '、'.join(missing))
    parse_round(data['round'])
    parse_desk(data['desk'])
    if not isinstance(data['permit'], str) or not data['permit']:
        raise ValueError('许可号无效')
    data['edition'] = _parse_int(data['edition'], '签样号')
    if data['disposition'] not in DISPOSITIONS:
        raise ValueError('回件处置无效')
    return data


def receipt_file(paper: Paper, disposition: str) -> dict:
    return {
        'round': paper.round, 'desk': paper.desk, 'permit': paper.permit,
        'edition': paper.edition, 'disposition': disposition,
    }


def receipt_text(paper: Paper, disposition: str) -> str:
    return json.dumps(receipt_file(paper, disposition), ensure_ascii=False)


class PairingConflict(Conflict):
    def __init__(self, message: str, papers: list[Paper]):
        super().__init__(message)
        self.papers = papers
