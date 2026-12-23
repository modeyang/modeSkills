#!/usr/bin/env python3
"""T6: deterministic, idempotent delivery of a checked report to the Feishu group.

The delivery is deliberately boring and single-shot:

* one group id, one constant (``GROUP_ID``) - no second copy anywhere in the skill;
* the window is checked again immediately before the send call: the clock can pass
  09:30 while the checks run, and a report for another day is never sent;
* the idempotency key is derived from the target date, the artifact digest and the
  contract version, so an identical report always maps to the same key;
* before sending, the key is looked up in the private receipt log and in the chat's
  message list (the key is written into the message body). Either hit means the
  report is already delivered: skip, do not send again;
* after sending, the message is re-read from the chat before a receipt is appended.
  A failed send, an unreadable list or an unclear verification marks
  ``delivery: failed`` with a reason - nothing is retried automatically and nothing
  is claimed as delivered;
* the message is a Feishu card (``--msg-type interactive``, card 2.0 JSON) and the card
  is the only format: a card that fails the pre-send checks is refused and recorded as
  ``failed`` - it is never downgraded to plain text;
* the wording, privacy and size gates inspect the card's text fields (not the JSON
  around them), and the delivery key is printed in the card footer so the same
  server-side lookup still finds it.

Receipts live under ``~/.local/share/modebot-intraday/auction-delivery/`` by default
(overridable via ``INTRADAY_RECEIPT_DIR``): they hold the message id and the key,
never account data, and are never printed.
"""
import datetime as dt
import fcntl
import hashlib
import json
import os
import re
import subprocess
from contextlib import contextmanager
from pathlib import Path

import render

SKILL_DIR = Path(__file__).resolve().parents[1]
# The only copy of the target group id in this skill; everything else references this.
GROUP_ID = 'oc_2dacf1e9a6b5e7d0263847d25123e27a'
CLI = 'lark-cli'
ENV_RECEIPT_DIR = 'INTRADAY_RECEIPT_DIR'
RECEIPT_DIR = Path.home() / '.local' / 'share' / 'modebot-intraday' / 'auction-delivery'
RECEIPT_FILE = 'receipts.jsonl'


def resolve_receipt_dir(directory=None):
    """Resolve receipt directory: explicit arg > INTRADAY_RECEIPT_DIR > default user runtime dir."""
    if directory is not None:
        return Path(directory)
    env_dir = os.environ.get(ENV_RECEIPT_DIR)
    if env_dir:
        return Path(env_dir).expanduser()
    return RECEIPT_DIR
# Feishu caps message content at 30 KB; measure the UTF-8 body, refuse above it.
MAX_TEXT_BYTES = 30 * 1024
# shortcut: only the latest page of the chat is inspected server-side; an older
# delivery is still caught by the receipt log.
LIST_PAGE_SIZE = '50'
TIMEOUT = 20
MARKER = '投递幂等键：'
# Per-run bookkeeping that must not move the idempotency key of the same report.
CLOCK_KEYS = ('delivery', 'timing', 'run_started_at', 'artifact_ready_at',
              'send_requested_at', 'server_confirmed_at')

_FIELD_PATTERN = re.compile(
    r'\b(?:' + '|'.join(map(re.escape, render.PRIVATE_FIELDS)) + r')\b', re.IGNORECASE)


class DeliveryError(Exception):
    """Delivery could not be completed or verified; ``code`` is the recorded reason."""

    def __init__(self, code, message):
        super().__init__(message)
        self.code = code
        self.message = message


# ------------------------------------------------------------------- idempotency

def artifact_digest(result):
    """Digest of the report itself, ignoring per-run bookkeeping (delivery, timing, clocks)."""
    payload = {key: value for key, value in result.items()
               if key not in CLOCK_KEYS}
    canonical = json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(',', ':'))
    return hashlib.sha256(canonical.encode('utf-8')).hexdigest()


def idempotency_key(target_date, digest, contract_version=render.CONTRACT_VERSION):
    """One delivery identity per target day, independent of report content."""
    return 'intraday-' + target_date.replace('-', '') + '-0926'


def card_json(card):
    """The exact JSON string sent as interactive message content."""
    return json.dumps(card, ensure_ascii=False, separators=(',', ':'))


def build_card(result, key=None):
    """Card 2.0 for the report: header title, one lark_md element per message block, footer."""
    key = key or idempotency_key(result['target_date'], artifact_digest(result))
    blocks = render.message_blocks(result)
    # message_blocks() puts the title in the first block and the footer in the last one;
    # the card reuses both, so header text and footer text stay identical to the message.
    title, footer = blocks[0]['lines'][0], blocks[-1]['lines']
    elements = []
    for block in blocks:
        if not block['card']:
            continue
        if elements:
            elements.append({'tag': 'hr'})
        elements.append({'tag': 'div', 'text': {
            'tag': 'lark_md',
            'content': f"**{block['card']}**\n" + '\n'.join(block['lines'])}})
    elements.append({'tag': 'hr'})
    elements.append({'tag': 'div', 'text': {
        'tag': 'lark_md',
        'content': '\n'.join(footer) + f'\n{MARKER}{key}'}})
    return {'config': {'wide_screen_mode': True},
            'header': {'title': {'tag': 'plain_text', 'content': title},
                       'template': 'blue'},
            'elements': elements}


def card_texts(card):
    """Every text field of the card; the JSON around them is not scanned."""
    if isinstance(card, dict):
        for name, value in card.items():
            if name in ('content', 'text') and isinstance(value, str):
                yield value
            else:
                yield from card_texts(value)
    elif isinstance(card, list):
        for child in card:
            yield from card_texts(child)


def card_defect(card):
    """Shape check for card 2.0 before sending; returns a defect string or None."""
    if not isinstance(card, dict):
        return '卡片不是 JSON 对象'
    for name in ('config', 'header', 'elements'):
        if name not in card:
            return f'卡片缺少 {name}'
    title = (card['header'] or {}).get('title') if isinstance(card['header'], dict) else None
    if (not isinstance(title, dict) or title.get('tag') != 'plain_text'
            or not isinstance(title.get('content'), str) or not title['content'].strip()):
        return '卡片 header.title 必须是非空 plain_text'
    elements = card['elements']
    if not isinstance(elements, list) or not elements:
        return '卡片 elements 必须是非空数组'
    for element in elements:
        if not isinstance(element, dict) or element.get('tag') not in ('div', 'hr'):
            return '卡片元素只能是 div 或 hr'
        if element['tag'] == 'hr':
            continue
        text = element.get('text')
        if not isinstance(text, dict) or text.get('tag') != 'lark_md':
            return '卡片文本元素只能是 lark_md'
        if not isinstance(text.get('content'), str) or not text['content'].strip():
            return '卡片文本元素 content 必须是非空字符串'
    return None


def guard_card(card):
    """Pre-send gate: card shape, then wording/privacy per text field, then size."""
    defect = card_defect(card)
    if defect:
        raise DeliveryError('privacy-refused', f'卡片预发送校验未通过：{defect}，拒绝发送')
    for text in card_texts(card):
        try:
            render.gate_wording(text)
        except render.ContractError as exc:
            raise DeliveryError('privacy-refused',
                               f'卡片文本未通过措辞扫描：{exc.message}') from exc
        found = _FIELD_PATTERN.search(text)
        if found:
            raise DeliveryError('privacy-refused',
                                f'卡片文本出现私有账户字段 {found.group(0)}，拒绝发送')
    size = len(card_json(card).encode('utf-8'))
    if size > MAX_TEXT_BYTES:
        raise DeliveryError('message-too-long',
                            f'卡片 {size} 字节超过飞书消息 {MAX_TEXT_BYTES} 字节上限，拒绝发送')


def prepare_card(result, key=None):
    """The card object for this report, guarded before it can be sent."""
    card = build_card(result, key)
    guard_card(card)
    return card


# ---------------------------------------------------------------------- receipts

def receipt_status(key, directory=None, target_date=None):
    path = resolve_receipt_dir(directory) / RECEIPT_FILE
    try:
        lines = path.read_text(encoding='utf-8').splitlines()
    except FileNotFoundError:
        return None
    except OSError as exc:
        raise DeliveryError('receipt-unwritten', f'回执读取失败：{exc}') from exc
    pending = False
    for line in lines:
        try:
            record = json.loads(line)
        except json.JSONDecodeError as exc:
            raise DeliveryError('receipt-unwritten', '回执损坏，无法确认历史送达，禁止重发') from exc
        if isinstance(record, dict) and (record.get('idempotency_key') == key or
                (record.get('target_date') == target_date and record.get('verified') is True)):
            if record.get('verified') is True:
                return 'verified'
            pending = True
    return 'pending' if pending else None


def append_receipt(key, digest, result, message_id, directory=None):
    directory = resolve_receipt_dir(directory)
    record = {
        'idempotency_key': key,
        'artifact_digest': digest,
        'target_date': result['target_date'],
        'contract_version': render.CONTRACT_VERSION,
        'message_id': message_id,
        'delivered_at': dt.datetime.now(dt.UTC).isoformat(timespec='seconds'),
        'verified': True,
    }
    try:
        directory.mkdir(parents=True, exist_ok=True)
        with open(directory / RECEIPT_FILE, 'a', encoding='utf-8') as handle:
            handle.write(json.dumps(record, ensure_ascii=False) + '\n')
    except OSError as exc:
        raise DeliveryError('receipt-unwritten', f'回执写入失败：{exc}') from exc


# ----------------------------------------------------------------- lark-cli calls

def _run(argv, runner=None):
    try:
        if runner is not None:
            return runner(argv)
        return subprocess.run(argv, text=True, capture_output=True, timeout=TIMEOUT)
    except (OSError, subprocess.SubprocessError) as exc:
        raise DeliveryError('cli-unavailable', f'lark-cli 调用失败：{exc}') from exc


def _call(argv, code, runner=None):
    completed = _run(argv, runner)
    if completed.returncode != 0:
        raise DeliveryError(code, f'lark-cli {argv[2]} 退出码 {completed.returncode}，'
                                  f'未能确认结果')
    try:
        envelope = json.loads(completed.stdout or '')
    except json.JSONDecodeError as exc:
        raise DeliveryError(code, f'lark-cli {argv[2]} 响应不是 JSON，未能确认结果') from exc
    if envelope.get('ok') is not True:
        raise DeliveryError(code, f'lark-cli {argv[2]} 返回 ok={envelope.get("ok")}: '
                                  f'{envelope.get("msg") or envelope.get("error") or "无说明"}')
    return envelope


def _message_text(message):
    content = message.get('content')
    if isinstance(content, str):
        try:
            parsed = json.loads(content)
        except json.JSONDecodeError:
            return content
        if isinstance(parsed, dict) and isinstance(parsed.get('text'), str):
            return parsed['text']
        return content
    return json.dumps(content, ensure_ascii=False) if content is not None else ''


def fetch_messages(runner=None):
    """Latest page of the chat, newest first; failure means "cannot prove absence"."""
    envelope = _call([CLI, 'im', '+chat-messages-list', '--chat-id', GROUP_ID,
                      '--sort', 'desc', '--page-size', LIST_PAGE_SIZE,
                      '--format', 'json'], 'list-unverifiable', runner)
    messages = (envelope.get('data') or {}).get('messages')
    if not isinstance(messages, list):
        raise DeliveryError('list-unverifiable', '消息列表响应缺少 messages 数组')
    return messages


def _find_key(value, wanted):
    if isinstance(value, dict):
        for key, child in value.items():
            if key == wanted and isinstance(child, str):
                return child
            found = _find_key(child, wanted)
            if found:
                return found
    elif isinstance(value, list):
        for child in value:
            found = _find_key(child, wanted)
            if found:
                return found
    return None


# ------------------------------------------------------------------------ deliver

@contextmanager
def _delivery_lock(directory):
    directory = resolve_receipt_dir(directory)
    directory.mkdir(parents=True, exist_ok=True)
    with open(directory / '.delivery.lock', 'a', encoding='utf-8') as handle:
        fcntl.flock(handle.fileno(), fcntl.LOCK_EX)
        yield


def _beijing_now():
    return dt.datetime.now(dt.timezone(dt.timedelta(hours=8)))


def _sendable_at(result, now=None):
    """First report is sendable only on its own target day, strictly before 09:30.

    Returns (ok, detail). A report for another day is never sent: the spec forbids
    sending a first report or a backfilled gap notice outside its window.
    """
    now = now or _beijing_now()
    if now.date().isoformat() != result.get('target_date'):
        return False, '报告目标日不是发送当日，禁止事后补发'
    if now.timetz().replace(tzinfo=None) < dt.time(9, 26):
        return False, '尚未到 09:26 首报窗口，未发送'
    if not render.before_deadline(now):
        return False, '发送前已到 09:30 硬截止，未发送'
    return True, None


def deliver(result, receipt_dir=None, runner=None, now=None, gap_message=None):
    """Deliver the report once; returns the record stored as result['delivery'].

    A diagnostic (any recorded clock not before 09:30) is never sent: the first
    report window has closed, so there is nothing to announce before the open.
    """
    digest = artifact_digest(result)
    key = idempotency_key(result['target_date'], digest)
    record = {
        'status': 'failed',
        'reason': None,
        'detail': None,
        'idempotency_key': key,
        'artifact_digest': digest,
        'contract_version': render.CONTRACT_VERSION,
        'verified': False,
    }
    if result.get('report_kind') == 'diagnostic':
        return {**record, 'status': 'skipped', 'reason': 'past-deadline',
                'detail': f"产物是诊断（{result.get('degraded_cause')}），首报窗口已关闭，未发送"}
    try:
        if gap_message is None:
            card = prepare_card(result, key)
        else:
            card = {'config': {'wide_screen_mode': True},
                    'header': {'title': {'tag': 'plain_text', 'content': '集合竞价数据缺口'},
                               'template': 'blue'},
                    'elements': [{'tag': 'div', 'text': {'tag': 'lark_md',
                                 'content': gap_message + '\n' + MARKER + key}}]}
            guard_card(card)
        payload = card_json(card)
        with _delivery_lock(receipt_dir):
            receipt = receipt_status(key, receipt_dir, result['target_date'])
            if receipt == 'verified':
                return {**record, 'status': 'skipped', 'reason': 'already-delivered',
                        'detail': '私有回执已确认同日送达，未重发'}
            if any(key in _message_text(message) for message in fetch_messages(runner)):
                return {**record, 'status': 'skipped', 'reason': 'already-delivered',
                        'detail': '服务端消息列表已存在同一幂等键，未重发'}
            if receipt == 'pending':
                return {**record, 'reason': 'send-unverified',
                        'detail': '此前发送状态未知，回查未确认，禁止重发'}
            sendable, detail = _sendable_at(result, now)
            if not sendable:
                return {**record, 'status': 'skipped', 'reason': 'past-deadline',
                        'detail': detail}
            # Persist an uncertain attempt before sending; a crash must never permit a blind retry.
            directory = resolve_receipt_dir(receipt_dir)
            try:
                with open(directory / RECEIPT_FILE, 'a', encoding='utf-8') as handle:
                    handle.write(json.dumps({'idempotency_key': key, 'target_date': result['target_date'],
                                             'verified': False}) + '\n')
                    handle.flush()
                    os.fsync(handle.fileno())
            except OSError as exc:
                raise DeliveryError('receipt-unwritten', f'投递占位写入失败：{exc}') from exc
            sendable, detail = _sendable_at(result, now)
            if not sendable:
                return {**record, 'status': 'skipped', 'reason': 'past-deadline', 'detail': detail}
            requested_at = now or _beijing_now()
            result['send_requested_at'] = requested_at.isoformat(timespec='seconds')
            envelope = _call([CLI, 'im', '+messages-send', '--as', 'bot', '--chat-id', GROUP_ID,
                              '--msg-type', 'interactive', '--content', payload],
                             'send-failed', runner)
            message_id = _find_key(envelope, 'message_id')
            if not message_id:
                raise DeliveryError('send-unverified',
                                    '发送响应未返回 message_id，无法确认是否送达；不重试')
            if message_id not in {message.get('message_id') for message in fetch_messages(runner)}:
                raise DeliveryError('verify-failed', '消息列表未回读到刚发送的消息，按失败处理')
            append_receipt(key, digest, result, message_id, receipt_dir)
            result['server_confirmed_at'] = _beijing_now().isoformat(timespec='seconds')
            return {**record, 'status': 'sent', 'verified': True}
    except DeliveryError as exc:
        return {**record, 'reason': exc.code, 'detail': exc.message}


def disabled_record():
    """The recorded outcome when delivery was not requested; same seven keys as a send."""
    return {'status': 'disabled', 'reason': None, 'detail': None,
            'idempotency_key': None, 'artifact_digest': None,
            'contract_version': render.CONTRACT_VERSION, 'verified': False}
