#!/usr/bin/env python3
"""T6: deterministic, idempotent delivery of a checked report to the Feishu group.

The delivery is deliberately boring and single-shot:

* one group id, one constant (``GROUP_ID``) - no second copy anywhere in the skill;
* the idempotency key is derived from the target date, the artifact digest and the
  contract version, so an identical report always maps to the same key;
* before sending, the key is looked up in the private receipt log and in the chat's
  message list (the key is written into the message body). Either hit means the
  report is already delivered: skip, do not send again;
* after sending, the message is re-read from the chat before a receipt is appended.
  A failed send, an unreadable list or an unclear verification marks
  ``delivery: failed`` with a reason - nothing is retried automatically and nothing
  is claimed as delivered;
* the body must pass the render-time privacy/wording scans and the documented
  Feishu content limit, otherwise nothing is sent at all.

Receipts live under ``user-data/auction-delivery/`` (git-ignored): they hold the
message id and the key, never account data, and are never printed.
"""
import datetime as dt
import hashlib
import json
import re
import subprocess
from pathlib import Path

import render

SKILL_DIR = Path(__file__).resolve().parents[1]
# The only copy of the target group id in this skill; everything else references this.
GROUP_ID = 'oc_2dacf1e9a6b5e7d0263847d25123e27a'
CLI = 'lark-cli'
RECEIPT_DIR = SKILL_DIR / 'user-data' / 'auction-delivery'
RECEIPT_FILE = 'receipts.jsonl'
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
    """Stable key: same day + same report + same contract -> same key, always."""
    material = f'auction-delivery|{contract_version}|{target_date}|{digest}'
    return hashlib.sha256(material.encode('utf-8')).hexdigest()


def prepare_body(result, key=None):
    """The message body: render_message() plus the key marker, guarded before send."""
    key = key or idempotency_key(result['target_date'], artifact_digest(result))
    body = render.render_message(result).rstrip('\n') + f'\n\n{MARKER}{key}\n'
    guard_body(body)
    return body


def guard_body(body):
    """Pre-send privacy gate: render's wording scan, private fields, content size."""
    try:
        render.gate_wording(body)
    except render.ContractError as exc:
        raise DeliveryError('privacy-refused', f'正文未通过措辞扫描：{exc.message}') from exc
    found = _FIELD_PATTERN.search(body)
    if found:
        raise DeliveryError('privacy-refused',
                            f'正文出现私有账户字段 {found.group(0)}，拒绝发送')
    size = len(body.encode('utf-8'))
    if size > MAX_TEXT_BYTES:
        raise DeliveryError('message-too-long',
                            f'正文 {size} 字节超过飞书消息 {MAX_TEXT_BYTES} 字节上限，拒绝发送')


# ---------------------------------------------------------------------- receipts

def receipt_exists(key, directory=None):
    path = Path(directory or RECEIPT_DIR) / RECEIPT_FILE
    try:
        lines = path.read_text(encoding='utf-8').splitlines()
    except OSError:
        return False
    for line in lines:
        try:
            record = json.loads(line)
        except json.JSONDecodeError:
            continue
        if isinstance(record, dict) and record.get('idempotency_key') == key:
            return True
    return False


def append_receipt(key, digest, result, message_id, directory=None):
    directory = Path(directory or RECEIPT_DIR)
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

def deliver(result, receipt_dir=None, runner=None):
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
        body = prepare_body(result, key)
        if receipt_exists(key, receipt_dir):
            return {**record, 'status': 'skipped', 'reason': 'already-delivered',
                    'detail': '私有回执已记录同一幂等键，未重发'}
        if any(key in _message_text(message) for message in fetch_messages(runner)):
            return {**record, 'status': 'skipped', 'reason': 'already-delivered',
                    'detail': '服务端消息列表已存在同一幂等键，未重发'}
        result['send_requested_at'] = dt.datetime.now(dt.timezone(dt.timedelta(hours=8))).isoformat(
            timespec='seconds')
        envelope = _call([CLI, 'im', '+messages-send', '--as', 'bot', '--chat-id', GROUP_ID,
                          '--text', body], 'send-failed', runner)
        message_id = _find_key(envelope, 'message_id')
        if not message_id:
            raise DeliveryError('send-unverified',
                                '发送响应未返回 message_id，无法确认是否送达；不重试')
        if message_id not in {message.get('message_id') for message in fetch_messages(runner)}:
            raise DeliveryError('verify-failed', '消息列表未回读到刚发送的消息，按失败处理')
        append_receipt(key, digest, result, message_id, receipt_dir)
        result['server_confirmed_at'] = dt.datetime.now(
            dt.timezone(dt.timedelta(hours=8))).isoformat(timespec='seconds')
        return {**record, 'status': 'sent', 'verified': True}
    except DeliveryError as exc:
        return {**record, 'reason': exc.code, 'detail': exc.message}


def disabled_record():
    """The recorded outcome when delivery was not requested; same seven keys as a send."""
    return {'status': 'disabled', 'reason': None, 'detail': None,
            'idempotency_key': None, 'artifact_digest': None,
            'contract_version': render.CONTRACT_VERSION, 'verified': False}
