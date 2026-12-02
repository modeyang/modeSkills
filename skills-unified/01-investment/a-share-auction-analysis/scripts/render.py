"""T5: artifact contract, Markdown/Feishu text, timing and contamination gates.

This module is OUTPUT_CONTRACT.md in code. It owns the ``auction.json`` validator,
both artifact texts, and the gates that make a misleading report unrepresentable:

* The report keeps five separate clocks: vendor observation (may be unknown),
  response assembly, run start, artifact ready, and send/confirm. A snapshot whose
  own timestamp or status does not describe the target day is refused (exit 5)
  rather than relabelled - see ``gate_timing``. Nothing at or after 09:30 is a
  first report; it is a diagnostic that may not be sent.
* Anything that looks like the continuous session (``last_price`` ...) or a private
  account field is refused at render time, independently of ``datasource``.
* Text may not claim a live pre-open report nor assert an expectation outcome.

Gates raise ``ContractError``; the engine turns that into exit code 5 and writes
nothing, so a violating artifact cannot exist on disk.
"""
import argparse
import datetime as dt
import json
import re
import sys
from pathlib import Path

import datasource

SHANGHAI = datasource.SHANGHAI
AUCTION_CLOSE = dt.time(9, 30)
# 上游在 09:25 撮合完成后报 'matched'，09:30 开盘后才转 'closed'；两者都表示竞价已终态。
FINAL_PHASES = frozenset({'matched', 'closed'})
CONTRACT_VERSION = '3.0'
SCHEMA_VERSION = 3
REPORT_KINDS = ('first_report', 'diagnostic')
DEGRADED_CAUSES = ('observed', 'assembly', 'run', 'ready')
DISCLAIMER = '仅供理论学习和理论练习使用，不构成投资建议'
DETAIL_NOTE = '完整底稿在本机产物 auction.md/auction.json，未提供可访问链接'
WATCHLIST_NOTE = '单只或少数样本只作为个股样本，不代表行业宽度或板块确认'
SOURCE_NOTE = '同花顺集合竞价 final 快照（market.auction-snapshot --stage final）'

# Continuous-session fields. datasource strips them at its boundary; this is the
# independent second assertion, so a future datasource change cannot leak them.
CONTINUOUS_FIELDS = ('last_price', 'open_price', 'prev_close', 'latest_price')
# Private account fields: masked in the holdings leg, refused here as a backstop.
PRIVATE_FIELDS = ('account', 'account_id', 'quantity', 'cost', 'market_value', 'pnl',
                  'profit', 'liability', 'broker', 'raw', 'cash', 'position_id',
                  'hold_rate', 'hold_profit')
# A report may never imply it was produced live before the open, in any mode.
# 09:26 stays legal only inside a timestamp (followed by ':' seconds), see TIMING_CLOCK.
TIMING_CLAIMS = ('实时', '盘中', '即时')
TIMING_CLOCK = re.compile(r'09:26(?!:)')
# A report may never assert an expectation outcome or a trade call.
JUDGEMENT_CLAIMS = ('超预期', '不及预期', '低于预期', '符合预期', '看多', '看空',
                    '建议买入', '建议卖出', '买入指令', '卖出指令', '目标价',
                    '大概率', '必涨', '必跌', '净流入', '真实订单')
# An observation-only forecast may describe counts but must not assert a direction.
DIRECTIONAL_CLAIMS = ('偏多', '偏空', '看涨', '看跌')

FORECAST_KEYS = ('kind', 'statement', 'conditions', 'support', 'counter', 'recheck_0935')
FORECAST_KINDS = ('provisional', 'observation_only')

REQUIRED_KEYS = ('schema_version', 'target_date', 'observed_at', 'assembled_at',
                 'run_started_at', 'artifact_ready_at', 'send_requested_at',
                 'server_confirmed_at', 'stage', 'data_status', 'degraded',
                 'degraded_cause', 'report_kind', 'request', 'universe', 'universe_source',
                 'quotes', 'sector_groups', 'sentiment', 'benchmark', 'recheck_anchors',
                 'holdings_note', 'gaps', 'timing', 'delivery', 'forecast')
HOLDINGS_KEYS = ('source', 'coverage', 'codes', 'freshness', 'distribution',
                 'missing_quotes', 'gaps')
# 2.3 新增（向后兼容）：逐只竞价事实与持仓来源差异，缺省时不出现。
HOLDINGS_OPTIONAL = ('items', 'mismatch')
HOLDING_ITEM_NUMBERS = ('auction_price', 'auction_pct', 'auction_amount',
                        'auction_volume_ratio', 'auction_turnover_pct', 'auction_unmatched')
TIMING_KEYS = ('elapsed_ms', 'budget_ms', 'budget_status', 'stages')
STAGE_KEYS = ('startup_ms', 'fetch_ms', 'render_ms', 'delivery_ms')
BUDGET_STATUSES = ('ok', 'over')
DELIVERY_KEYS = ('status', 'reason', 'detail', 'idempotency_key', 'artifact_digest',
                 'contract_version', 'verified')
DELIVERY_STATUSES = ('disabled', 'sent', 'skipped', 'failed')
# Exactly the codes deliver.py emits; the contract lists the same set.
DELIVERY_REASONS = ('already-delivered', 'send-failed', 'send-unverified', 'verify-failed',
                    'list-unverifiable', 'privacy-refused', 'message-too-long',
                    'receipt-unwritten', 'cli-unavailable', 'past-deadline')
SENTIMENT_BUCKETS = ('limit_up_price_open', 'high_open', 'flat_open', 'low_open')
VOLUME_BUCKETS = ('>=2', '1-2', '0.5-1', '<0.5', 'missing')
DERIVED_NUMBERS = ('unmatched_share', 'turnover_pct', 'amount_to_float_cap_pct')
QUOTE_NUMBERS = ('auction_price', 'auction_pct', 'auction_volume', 'auction_amount',
                 'auction_unmatched', 'auction_volume_ratio')

SECTIONS = ('竞价快照', '指数', '板块分组', '市场情绪', '前一日基准', '09:35 复核锚点',
            '持仓联动', '观察池', '缺口', '数据说明')
MESSAGE_SECTIONS = ('一、指数', '二、持仓', '三、观察池', '四、09:35 复核点',
                    '五、缺口')
# Card section labels, in the order message_blocks() emits them.
CARD_SECTIONS = ('预判', '宽度与条件', '指数', '持仓', '观察池', '09:35 复核点', '缺口')


class ContractError(Exception):
    """An artifact would violate OUTPUT_CONTRACT.md, so none may be written."""

    def __init__(self, code, message):
        super().__init__(message)
        self.code = code
        self.message = message


# --------------------------------------------------------------------------- gates

def _clock(value):
    """Aware datetime from ms since epoch, or None."""
    if not isinstance(value, (int, float)) or isinstance(value, bool) or value <= 0:
        return None
    return dt.datetime.fromtimestamp(value / 1000, SHANGHAI)


def as_of_from_snapshot(snapshot):
    """The response assembly timestamp; the wall clock is never consulted."""
    assembled = _clock((snapshot or {}).get('timestamp'))
    if assembled is None:
        raise ContractError('timing-unavailable',
                            '竞价快照缺少可用的 timestamp，无法推导响应组装时间')
    return assembled


def observed_from_snapshot(snapshot):
    """Vendor market observation time, when the upstream states one; else None.

    Assembly time is not an observation: this vendor returns the response build
    moment only, so a missing observation stays null instead of being backfilled
    from ``timestamp``.
    """
    return _clock((snapshot or {}).get('observed_at'))


def before_deadline(clock):
    """Strictly before 09:30. Exactly 09:30 is already the continuous session."""
    return clock is not None and clock.time() < AUCTION_CLOSE


def is_degraded(assembled_at, run_started_at=None, artifact_ready_at=None, observed_at=None):
    """True when any recorded clock leaves the 09:26 first-report window."""
    return degraded_cause(observed_at, assembled_at, run_started_at,
                          artifact_ready_at) is not None


def degraded_cause(observed_at=None, assembled_at=None, run_started_at=None,
                   artifact_ready_at=None):
    """The earliest clock not strictly before 09:30: 'observed'/'assembly'/'run'/'ready'."""
    candidates = (('observed', observed_at), ('assembly', assembled_at),
                  ('run', run_started_at), ('ready', artifact_ready_at))
    for cause, clock in candidates:
        if clock is not None and not before_deadline(clock):
            return cause
    return None


def stamp_ready(result, ready_at):
    """Record artifact readiness and re-derive degraded / report_kind from it."""
    observed = result.get('observed_at')
    cause = degraded_cause(
        dt.datetime.fromisoformat(observed) if observed else None,
        dt.datetime.fromisoformat(result['assembled_at']),
        dt.datetime.fromisoformat(result['run_started_at']), ready_at)
    result['artifact_ready_at'] = ready_at.isoformat()
    result['degraded'] = cause is not None
    result['degraded_cause'] = cause
    result['report_kind'] = 'diagnostic' if cause is not None else 'first_report'
    return result


def gate_timing(snapshot, target_date):
    """Refuse - never relabel - a snapshot that does not describe `target_date`.

    Relabelling cannot be made truthful: `assembled_at` must equal the snapshot timestamp,
    so a snapshot from another day (or a non-final status / open phase) would keep a
    timestamp that contradicts the report's own target day. Refusing is the only rule
    that cannot produce a false pre-open claim.
    """
    assembled = as_of_from_snapshot(snapshot)
    status = (snapshot or {}).get('data_status')
    if status != 'final':
        raise ContractError('timing-mismatch',
                            f'竞价快照 data_status={status}，非 final 不得作为竞价结论')
    phase = (snapshot or {}).get('auction_phase')
    if phase is not None and phase not in FINAL_PHASES:
        raise ContractError('timing-mismatch',
                            f'竞价快照 auction_phase={phase} 与 data_status=final 不一致')
    if assembled.date() != target_date:
        raise ContractError('timing-mismatch',
                            f'快照 timestamp 属于 {assembled.date()}，与目标日 {target_date} 不一致；'
                            f'拒绝生成跨日产物')
    observed = observed_from_snapshot(snapshot)
    if observed is not None and observed.date() != target_date:
        raise ContractError('timing-mismatch',
                            f'供应商观测时间属于 {observed.date()}，与目标日 {target_date} 不一致；'
                            f'拒绝生成跨日产物')
    return assembled


def _keys(value):
    if isinstance(value, dict):
        for key, child in value.items():
            yield key
            yield from _keys(child)
    elif isinstance(value, list):
        for child in value:
            yield from _keys(child)


def gate_contamination(payload):
    """Render-time, independent of datasource: no continuous-session field may pass."""
    found = sorted({key for key in _keys(payload) if key in CONTINUOUS_FIELDS})
    if found:
        raise ContractError('continuous-session-field',
                            f'产物出现连续竞价字段 {"、".join(found)}，拒绝写入')


def gate_wording(text):
    """No text may claim a live pre-open report or assert an expectation outcome."""
    for phrase in TIMING_CLAIMS + JUDGEMENT_CLAIMS:
        if phrase in text:
            raise ContractError('forbidden-wording',
                                f'产物文本出现禁用措辞「{phrase}」，拒绝写入')
    if TIMING_CLOCK.search(text):
        raise ContractError('forbidden-wording',
                            '产物文本在时点行之外出现 09:26 时点，拒绝写入')


# ---------------------------------------------------------------------- validator

def _is_number(value):
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def _is_int(value):
    return isinstance(value, int) and not isinstance(value, bool)


def _is_text(value):
    return isinstance(value, str) and value != ''


def _is_date(value):
    if not isinstance(value, str) or len(value) != 10:
        return False
    try:
        dt.date.fromisoformat(value)
    except ValueError:
        return False
    return True


def _is_as_of(value):
    if not isinstance(value, str):
        return False
    try:
        return dt.datetime.fromisoformat(value).tzinfo is not None
    except ValueError:
        return False


def _is_digest(value):
    return isinstance(value, str) and len(value) == 64 and all(
        char in '0123456789abcdef' for char in value)


def _validate_request(request, errors):
    if not isinstance(request, dict):
        errors.append('request 必须是对象')
        return
    for key in ('command', 'stage', 'source'):
        if not _is_text(request.get(key)):
            errors.append(f'request.{key} 必须是非空字符串')
    codes = request.get('codes')
    if not isinstance(codes, list) or not codes or not all(_is_text(code) for code in codes):
        errors.append('request.codes 必须是非空字符串数组')


def _validate_universe(universe, errors):
    if not isinstance(universe, list) or not universe:
        errors.append('universe 必须是非空数组')
        return
    for index, row in enumerate(universe):
        if not isinstance(row, dict):
            errors.append(f'universe[{index}] 必须是对象')
            continue
        if not _is_text(row.get('thscode')):
            errors.append(f'universe[{index}].thscode 必须是非空字符串')
        for key in ('ticker', 'name'):
            if row.get(key) is not None and not isinstance(row.get(key), str):
                errors.append(f'universe[{index}].{key} 必须是字符串或 null')
        roles = row.get('source_roles')
        if not isinstance(roles, list) or not roles or not all(_is_text(role) for role in roles):
            errors.append(f'universe[{index}].source_roles 必须是非空字符串数组')
        for key in ('direction', 'declared_role', 'condition_text', 'invalidation_text'):
            if row.get(key) is not None and not isinstance(row.get(key), str):
                errors.append(f'universe[{index}].{key} 必须是字符串或 null')
        if 'threshold' in row:
            _validate_threshold(row.get('threshold'), index, errors)


def _validate_threshold(value, index, errors):
    """2.3 结构化冻结阈值：只允许 close_price + >=/<= + 数值 + close 窗口。"""
    if value is None:
        return
    if not isinstance(value, dict):
        errors.append(f'universe[{index}].threshold 必须是对象或 null')
        return
    if value.get('metric') != 'close_price':
        errors.append(f"universe[{index}].threshold.metric 必须是 'close_price'")
    if value.get('op') not in ('>=', '<='):
        errors.append(f"universe[{index}].threshold.op 必须是 '>=' 或 '<='")
    if value.get('window') != 'close':
        errors.append(f"universe[{index}].threshold.window 必须是 'close'")
    if not _is_number(value.get('value')):
        errors.append(f'universe[{index}].threshold.value 必须是数值')


def _validate_quotes(quotes, errors):
    if not isinstance(quotes, list) or not quotes:
        errors.append('quotes 必须是非空数组')
        return
    for index, quote in enumerate(quotes):
        if not isinstance(quote, dict):
            errors.append(f'quotes[{index}] 必须是对象')
            continue
        if not _is_text(quote.get('thscode')):
            errors.append(f'quotes[{index}].thscode 必须是非空字符串')
        for key in QUOTE_NUMBERS:
            value = quote.get(key)
            if value is not None and not _is_number(value):
                errors.append(f'quotes[{index}].{key} 必须是数值或 null')
        derived = quote.get('derived')
        if not isinstance(derived, dict):
            errors.append(f'quotes[{index}].derived 必须是对象')
            continue
        for key in ('pct_bucket', 'volume_ratio_bucket'):
            if not _is_text(derived.get(key)):
                errors.append(f'quotes[{index}].derived.{key} 必须是非空字符串')
        for key in DERIVED_NUMBERS:
            if key not in derived:
                errors.append(f'quotes[{index}].derived 缺少 {key}')
            elif derived[key] is not None and not _is_number(derived[key]):
                errors.append(f'quotes[{index}].derived.{key} 必须是数值或 null')


def _validate_sector_groups(groups, errors):
    if not isinstance(groups, list):
        errors.append('sector_groups 必须是数组')
        return
    for index, group in enumerate(groups):
        if not isinstance(group, dict):
            errors.append(f'sector_groups[{index}] 必须是对象')
            continue
        if not _is_text(group.get('label')):
            errors.append(f'sector_groups[{index}].label 必须是非空字符串')
        for key in ('count', 'limit_up_price_open'):
            if not _is_int(group.get(key)):
                errors.append(f'sector_groups[{index}].{key} 必须是整数')
        if group.get('mean_pct') is not None and not _is_number(group.get('mean_pct')):
            errors.append(f'sector_groups[{index}].mean_pct 必须是数值或 null')
        if not isinstance(group.get('roles'), list):
            errors.append(f'sector_groups[{index}].roles 必须是数组')
        members = group.get('members')
        if not isinstance(members, list) or not members:
            errors.append(f'sector_groups[{index}].members 必须是非空数组')


def _validate_sentiment(sentiment, errors):
    if not isinstance(sentiment, dict):
        errors.append('sentiment 必须是对象')
        return
    for key in ('sample_size', 'priced_sample_size', 'missing_pct_count'):
        if not _is_int(sentiment.get(key)):
            errors.append(f'sentiment.{key} 必须是整数')
    for key in ('mean_pct', 'median_pct'):
        if sentiment.get(key) is not None and not _is_number(sentiment.get(key)):
            errors.append(f'sentiment.{key} 必须是数值或 null')
    distribution = sentiment.get('open_distribution')
    if not isinstance(distribution, dict):
        errors.append('sentiment.open_distribution 必须是对象')
    else:
        for bucket in SENTIMENT_BUCKETS:
            entry = distribution.get(bucket)
            if not isinstance(entry, dict) or not _is_int(entry.get('count')):
                errors.append(f'sentiment.open_distribution.{bucket} 必须含整数 count')
        names = (distribution.get('limit_up_price_open') or {}).get('names')
        if not isinstance(names, list):
            errors.append('sentiment.open_distribution.limit_up_price_open.names 必须是数组')
    buckets = sentiment.get('volume_ratio_buckets')
    if not isinstance(buckets, dict) or set(buckets) != set(VOLUME_BUCKETS):
        errors.append('sentiment.volume_ratio_buckets 必须恰好覆盖 '
                      + '/'.join(VOLUME_BUCKETS))
    thresholds = sentiment.get('thresholds')
    if not isinstance(thresholds, dict) or thresholds.get('calibration') != 'none':
        errors.append("sentiment.thresholds.calibration 必须是 'none'（不得声称已校准）")
    elif not _is_text(thresholds.get('note')):
        errors.append('sentiment.thresholds.note 必须是非空字符串')


def _validate_benchmark(benchmark, errors):
    if benchmark is None:
        return
    if not isinstance(benchmark, dict):
        errors.append('benchmark 必须是对象或 null')
        return
    if benchmark.get('role') != 'context_only':
        errors.append("benchmark.role 必须是 'context_only'")
    if not isinstance(benchmark.get('requested_date'), str):
        errors.append('benchmark.requested_date 必须是字符串')
    if not _is_int(benchmark.get('item_count')):
        errors.append('benchmark.item_count 必须是整数')
    for key in ('items', 'tags'):
        if not isinstance(benchmark.get(key), list):
            errors.append(f'benchmark.{key} 必须是数组')
    if not _is_text(benchmark.get('note')):
        errors.append('benchmark.note 必须是非空字符串')
    if 'ladder' not in benchmark:
        errors.append('benchmark 缺少 ladder（无数据时为 null）')
    else:
        _validate_ladder(benchmark.get('ladder'), errors)


def _validate_ladder(ladder, errors):
    if ladder is None:
        return
    if not isinstance(ladder, dict):
        errors.append('benchmark.ladder 必须是对象或 null')
        return
    if ladder.get('role') != 'context_only':
        errors.append("benchmark.ladder.role 必须是 'context_only'")
    if not isinstance(ladder.get('date'), str):
        errors.append('benchmark.ladder.date 必须是字符串')
    if ladder.get('max_board_num') is not None and not _is_int(ladder.get('max_board_num')):
        errors.append('benchmark.ladder.max_board_num 必须是整数或 null')
    tiers = ladder.get('tier_counts')
    if not isinstance(tiers, dict) or not all(_is_int(count) for count in tiers.values()):
        errors.append('benchmark.ladder.tier_counts 必须是 {梯队: 整数}')
    if not _is_int(ladder.get('entry_count')):
        errors.append('benchmark.ladder.entry_count 必须是整数')
    continuation = ladder.get('continuation')
    if not isinstance(continuation, dict):
        errors.append('benchmark.ladder.continuation 必须是对象')
    else:
        for key in ('observed', 'sealed'):
            if not _is_int(continuation.get(key)):
                errors.append(f'benchmark.ladder.continuation.{key} 必须是整数')
        rate = continuation.get('rate')
        if rate is not None and not _is_number(rate):
            errors.append('benchmark.ladder.continuation.rate 必须是数值或 null')
    if ladder.get('calibration') != 'none':
        errors.append("benchmark.ladder.calibration 必须是 'none'（不得声称已校准）")
    if not _is_text(ladder.get('note')):
        errors.append('benchmark.ladder.note 必须是非空字符串')


def _validate_timing(timing, errors):
    if not isinstance(timing, dict):
        errors.append('timing 必须是对象')
        return
    unknown = sorted(set(timing) - set(TIMING_KEYS))
    if unknown:
        errors.append(f'timing 出现契约外键 {unknown}')
    for key in ('elapsed_ms', 'budget_ms'):
        if not _is_int(timing.get(key)) or timing[key] < 0:
            errors.append(f'timing.{key} 必须是非负整数')
    stages = timing.get('stages')
    if stages is not None and not isinstance(stages, dict):
        errors.append('timing.stages 必须是对象或 null（分段耗时）')
    elif stages is not None:
        unknown = sorted(set(stages) - set(STAGE_KEYS))
        if unknown:
            errors.append(f'timing.stages 出现契约外键 {unknown}')
        for key in STAGE_KEYS:
            value = stages.get(key)
            if value is not None and (not _is_int(value) or value < 0):
                errors.append(f'timing.stages.{key} 必须是非负整数或 null')
    status = timing.get('budget_status')
    if status not in BUDGET_STATUSES:
        errors.append('timing.budget_status 必须是 ' + '/'.join(BUDGET_STATUSES))
    elif _is_int(timing.get('elapsed_ms')) and _is_int(timing.get('budget_ms')):
        expected = 'over' if timing['elapsed_ms'] > timing['budget_ms'] else 'ok'
        if status != expected:
            errors.append(f"timing.budget_status 必须是 '{expected}'（按 elapsed_ms 与 budget_ms 推导）")


def _validate_delivery(record, errors):
    if not isinstance(record, dict):
        errors.append('delivery 必须是对象（未投递时为 disabled 记录）')
        return
    missing = [key for key in DELIVERY_KEYS if key not in record]
    if missing:
        errors.append(f'delivery 缺少键 {missing}')
    unknown = sorted(set(record) - set(DELIVERY_KEYS))
    if unknown:
        errors.append(f'delivery 出现契约外键 {unknown}')
    status = record.get('status')
    if status not in DELIVERY_STATUSES:
        errors.append('delivery.status 必须是 ' + '/'.join(DELIVERY_STATUSES))
    reason = record.get('reason')
    if status in ('skipped', 'failed'):
        if reason not in DELIVERY_REASONS:
            errors.append('delivery.reason 必须是已记录的失败/跳过原因')
    elif reason is not None:
        errors.append('delivery.reason 只在 skipped/failed 时出现')
    detail = record.get('detail')
    if detail is not None and not isinstance(detail, str):
        errors.append('delivery.detail 必须是字符串或 null')
    key = record.get('idempotency_key')
    if key is not None and not (isinstance(key, str) and re.fullmatch(r'intraday-\d{8}-0926', key)):
        errors.append('delivery.idempotency_key 必须是目标日投递键或 null')
    digest = record.get('artifact_digest')
    if digest is not None and not _is_digest(digest):
        errors.append('delivery.artifact_digest 必须是 sha256 十六进制或 null')
    if record.get('contract_version') != CONTRACT_VERSION:
        errors.append(f'delivery.contract_version 必须是 {CONTRACT_VERSION}')
    verified = record.get('verified')
    if not isinstance(verified, bool):
        errors.append('delivery.verified 必须是布尔值')
    elif status == 'sent' and not verified:
        errors.append("delivery.status='sent' 时 verified 必须为 true（发送后已回读）")
    elif status != 'sent' and verified:
        errors.append('delivery.verified 只在本条消息已送达时为 true')


def _validate_forecast(forecast, errors):
    if not isinstance(forecast, dict):
        errors.append('forecast 必须是对象')
        return
    if forecast.get('kind') not in FORECAST_KINDS:
        errors.append('forecast.kind 必须是 ' + '/'.join(FORECAST_KINDS))
    if not _is_text(forecast.get('statement')):
        errors.append('forecast.statement 必须是非空字符串')
    for key in ('conditions', 'support', 'counter', 'recheck_0935'):
        values = forecast.get(key)
        if not isinstance(values, list) or not all(isinstance(v, str) and v for v in values):
            errors.append(f'forecast.{key} 必须是非空字符串数组')
    texts = [forecast.get('statement') or '']
    for key in ('conditions', 'support', 'counter', 'recheck_0935'):
        texts += [item for item in forecast.get(key) or [] if isinstance(item, str)]
    for phrase in TIMING_CLAIMS + JUDGEMENT_CLAIMS:
        if any(phrase in text for text in texts):
            errors.append(f'forecast 文本出现禁用措辞「{phrase}」')
    if forecast.get('kind') == 'observation_only' and _is_text(forecast.get('statement')):
        found = [phrase for phrase in DIRECTIONAL_CLAIMS
                 if phrase in forecast['statement']]
        if found:
            errors.append('forecast.kind=observation_only 时 statement 不得含方向结论'
                          f'（出现 {"、".join(found)}）')
    for key in ('sample_breadth', 'market_breadth'):
        if key in forecast and not isinstance(forecast[key], dict):
            errors.append(f'forecast.{key} 必须是对象')


def _validate_indices(indices, errors):
    """2.3 新增键：指数参考块，缺数保持 null，观测时间可为 null。"""
    if not isinstance(indices, dict):
        errors.append('indices 必须是对象')
        return
    if indices.get('role') != 'context_only':
        errors.append("indices.role 必须是 'context_only'")
    for key in ('source', 'caliber'):
        if not _is_text(indices.get(key)):
            errors.append(f'indices.{key} 必须是非空字符串')
    for key in ('assembled_at', 'observed_at'):
        value = indices.get(key)
        if value is not None and not _is_as_of(value):
            errors.append(f'indices.{key} 必须是带时区的 ISO8601 字符串或 null')
    items = indices.get('items')
    if not isinstance(items, list):
        errors.append('indices.items 必须是数组')
        return
    for index, item in enumerate(items):
        if not isinstance(item, dict):
            errors.append(f'indices.items[{index}] 必须是对象')
            continue
        if not _is_text(item.get('thscode')):
            errors.append(f'indices.items[{index}].thscode 必须是非空字符串')
        if item.get('name') is not None and not isinstance(item.get('name'), str):
            errors.append(f'indices.items[{index}].name 必须是字符串或 null')
        for key in ('level', 'reference_close', 'pct'):
            if key not in item:
                errors.append(f'indices.items[{index}] 缺少 {key}')
            elif item[key] is not None and not _is_number(item[key]):
                errors.append(f'indices.items[{index}].{key} 必须是数值或 null')
    if not isinstance(indices.get('gaps'), list) or not all(
            isinstance(gap, str) for gap in indices['gaps']):
        errors.append('indices.gaps 必须是字符串数组')


def _validate_anchors(anchors, errors):
    if not isinstance(anchors, list):
        errors.append('recheck_anchors 必须是数组')
        return
    for index, anchor in enumerate(anchors):
        if not isinstance(anchor, dict):
            errors.append(f'recheck_anchors[{index}] 必须是对象')
            continue
        for key in ('kind', 'text'):
            if not _is_text(anchor.get(key)):
                errors.append(f'recheck_anchors[{index}].{key} 必须是非空字符串')


def _validate_holdings(note, errors):
    if not isinstance(note, dict):
        errors.append('holdings_note 必须是对象（未启用时为空对象）')
        return
    unknown = sorted(set(note) - set(HOLDINGS_KEYS) - set(HOLDINGS_OPTIONAL))
    if unknown:
        errors.append(f'holdings_note 出现契约外键 {unknown}')
    if not note:
        return
    if note.get('coverage') != 'unknown':
        errors.append("holdings_note.coverage 必须是 'unknown'（不声称覆盖完整）")
    if note.get('source') is not None and not isinstance(note.get('source'), str):
        errors.append('holdings_note.source 必须是字符串或 null')
    if not _is_int(note.get('codes')):
        errors.append('holdings_note.codes 必须是整数')
    if not isinstance(note.get('freshness'), dict):
        errors.append('holdings_note.freshness 必须是对象')
    if not isinstance(note.get('distribution'), dict):
        errors.append('holdings_note.distribution 必须是对象')
    for key in ('missing_quotes', 'gaps'):
        values = note.get(key)
        if not isinstance(values, list) or not all(isinstance(v, str) for v in values):
            errors.append(f'holdings_note.{key} 必须是字符串数组')
    if 'items' in note:
        _validate_holding_items(note.get('items'), errors)
    if 'mismatch' in note:
        mismatch = note.get('mismatch')
        if not isinstance(mismatch, dict):
            errors.append('holdings_note.mismatch 必须是对象')
        else:
            if mismatch.get('status') != 'unknown':
                errors.append("holdings_note.mismatch.status 必须是 'unknown'")
            for key in ('only_in_watchlist', 'only_in_reader'):
                values = mismatch.get(key)
                if not isinstance(values, list) or not all(isinstance(v, str) for v in values):
                    errors.append(f'holdings_note.mismatch.{key} 必须是字符串数组')


def _validate_watchlist_groups(groups, errors):
    """2.3 新增：按冻结用途分组，成员只留竞价事实与冻结条件。"""
    if not isinstance(groups, list):
        errors.append('watchlist_groups 必须是数组')
        return
    for index, group in enumerate(groups):
        if not isinstance(group, dict):
            errors.append(f'watchlist_groups[{index}] 必须是对象')
            continue
        for key in ('purpose', 'label'):
            if not _is_text(group.get(key)):
                errors.append(f'watchlist_groups[{index}].{key} 必须是非空字符串')
        if not _is_int(group.get('count')):
            errors.append(f'watchlist_groups[{index}].count 必须是整数')
        members = group.get('members')
        if not isinstance(members, list):
            errors.append(f'watchlist_groups[{index}].members 必须是数组')
            continue
        for position, member in enumerate(members):
            if not isinstance(member, dict):
                errors.append(f'watchlist_groups[{index}].members[{position}] 必须是对象')
                continue
            if not _is_text(member.get('thscode')):
                errors.append(f'watchlist_groups[{index}].members[{position}].thscode '
                              '必须是非空字符串')
            if member.get('status') not in ('pending_close', 'manual'):
                errors.append(f'watchlist_groups[{index}].members[{position}].status '
                              "只能是 pending_close/manual")
            for key in ('auction_price', 'auction_pct', 'auction_amount',
                        'auction_volume_ratio'):
                if key in member and member[key] is not None and not _is_number(member[key]):
                    errors.append(f'watchlist_groups[{index}].members[{position}].{key} '
                                  '必须是数值或 null')
            distance = member.get('threshold_distance')
            if distance is not None:
                if not isinstance(distance, dict):
                    errors.append(f'watchlist_groups[{index}].members[{position}]'
                                  '.threshold_distance 必须是对象或 null')
                elif distance.get('status') != 'pending_close':
                    errors.append('threshold_distance.status 必须是 pending_close')


def _validate_holding_items(items, errors):
    """逐只竞价事实：缺字段为 null 并列 missing_fields，真实 0 保持 0。"""
    if not isinstance(items, list):
        errors.append('holdings_note.items 必须是数组')
        return
    for index, item in enumerate(items):
        if not isinstance(item, dict):
            errors.append(f'holdings_note.items[{index}] 必须是对象')
            continue
        if not _is_text(item.get('thscode')):
            errors.append(f'holdings_note.items[{index}].thscode 必须是非空字符串')
        if item.get('name') is not None and not isinstance(item.get('name'), str):
            errors.append(f'holdings_note.items[{index}].name 必须是字符串或 null')
        for key in ('unmatched_caliber', 'yesterday_caliber'):
            if not _is_text(item.get(key)):
                errors.append(f'holdings_note.items[{index}].{key} 必须是非空字符串')
        for key in HOLDING_ITEM_NUMBERS:
            if key not in item:
                errors.append(f'holdings_note.items[{index}] 缺少 {key}')
            elif item[key] is not None and not _is_number(item[key]):
                errors.append(f'holdings_note.items[{index}].{key} 必须是数值或 null')
        if item.get('yesterday_ratio') is not None:
            errors.append('holdings_note.items[].yesterday_ratio 口径未核实，必须是 null')
        for key in ('amount_unit', 'volume_unit'):
            if item.get(key) not in (None, 'yuan', 'hand'):
                errors.append(f'holdings_note.items[{index}].{key} 只能是 null/yuan/hand')
        missing = item.get('missing_fields')
        if not isinstance(missing, list) or not all(isinstance(v, str) for v in missing):
            errors.append(f'holdings_note.items[{index}].missing_fields 必须是字符串数组')


def validate_auction(payload):
    """OUTPUT_CONTRACT.md as code: returns violations, empty list means valid.

    Reusable by T7's CI gate and by ``python3 scripts/render.py --validate <path>``.
    """
    if not isinstance(payload, dict):
        return ['顶层必须是 JSON 对象']
    errors = [f'缺少键 {key}' for key in REQUIRED_KEYS if key not in payload]
    if payload.get('schema_version') != SCHEMA_VERSION:
        errors.append(f'schema_version 必须是 {SCHEMA_VERSION}')
    target = payload.get('target_date')
    if not _is_date(target):
        errors.append('target_date 必须是 YYYY-MM-DD')
    assembled_text = payload.get('assembled_at')
    assembled = None
    if not isinstance(assembled_text, str) or not _is_as_of(assembled_text):
        errors.append('assembled_at 必须是带时区的 ISO8601 字符串（响应组装时间）')
    else:
        assembled = dt.datetime.fromisoformat(assembled_text)
        if _is_date(target) and assembled.date().isoformat() != target:
            errors.append('assembled_at 的日期必须等于 target_date')
    observed_text = payload.get('observed_at')
    observed = None
    if observed_text is not None:
        if not isinstance(observed_text, str) or not _is_as_of(observed_text):
            errors.append('observed_at 必须是带时区的 ISO8601 字符串或 null')
        else:
            observed = dt.datetime.fromisoformat(observed_text)
            if _is_date(target) and observed.date().isoformat() != target:
                errors.append('observed_at 的日期必须等于 target_date')
    started_text = payload.get('run_started_at')
    started = None
    if not isinstance(started_text, str) or not _is_as_of(started_text):
        errors.append('run_started_at 必须是带时区的 ISO8601 字符串')
    else:
        started = dt.datetime.fromisoformat(started_text)
    ready_text = payload.get('artifact_ready_at')
    ready = None
    if not isinstance(ready_text, str) or not _is_as_of(ready_text):
        errors.append('artifact_ready_at 必须是带时区的 ISO8601 字符串')
    else:
        ready = dt.datetime.fromisoformat(ready_text)
    for key in ('send_requested_at', 'server_confirmed_at'):
        text = payload.get(key)
        if text is not None and (not isinstance(text, str) or not _is_as_of(text)):
            errors.append(f'{key} 必须是带时区的 ISO8601 字符串或 null')
    degraded = payload.get('degraded')
    cause = payload.get('degraded_cause')
    if not isinstance(degraded, bool):
        errors.append('degraded 必须是布尔值')
    else:
        expected = degraded_cause(observed, assembled, started, ready)
        if cause != expected:
            errors.append('degraded_cause 必须是五个时点中最早越过 09:30 的那个，或 null')
        if degraded != (expected is not None):
            errors.append('degraded 必须等于「任一记录时点不早于 09:30」')
    report_kind = payload.get('report_kind')
    if report_kind not in REPORT_KINDS:
        errors.append('report_kind 必须是 ' + '/'.join(REPORT_KINDS))
    elif report_kind != ('diagnostic' if degraded else 'first_report'):
        errors.append("report_kind 必须与 degraded 一致（越窗只能是 diagnostic）")
    if payload.get('stage') != 'final':
        errors.append("stage 必须是 'final'")
    if payload.get('data_status') != 'final':
        errors.append("data_status 必须是 'final'（非 final 在时序门被拒绝）")
    if not isinstance(payload.get('universe_source'), dict):
        errors.append('universe_source 必须是对象')
    _validate_request(payload.get('request'), errors)
    _validate_universe(payload.get('universe'), errors)
    _validate_quotes(payload.get('quotes'), errors)
    _validate_sector_groups(payload.get('sector_groups'), errors)
    _validate_sentiment(payload.get('sentiment'), errors)
    _validate_benchmark(payload.get('benchmark'), errors)
    _validate_anchors(payload.get('recheck_anchors'), errors)
    _validate_forecast(payload.get('forecast'), errors)
    if 'indices' in payload:
        _validate_indices(payload.get('indices'), errors)
    if 'watchlist_groups' in payload:
        _validate_watchlist_groups(payload.get('watchlist_groups'), errors)
    if 'direction_entries' in payload:
        entries = payload.get('direction_entries')
        if not isinstance(entries, list) or not all(
                isinstance(entry, dict) and _is_text(entry.get('purpose'))
                and _is_text(entry.get('label')) for entry in entries):
            errors.append('direction_entries 必须是 [{purpose, label}] 数组')
    _validate_holdings(payload.get('holdings_note'), errors)
    _validate_timing(payload.get('timing'), errors)
    _validate_delivery(payload.get('delivery'), errors)
    gaps = payload.get('gaps')
    if not isinstance(gaps, list) or not all(isinstance(gap, str) for gap in gaps):
        errors.append('gaps 必须是字符串数组')
    keys = set(_keys(payload))
    for field in CONTINUOUS_FIELDS:
        if field in keys:
            errors.append(f'不得出现连续竞价字段 {field}')
    for field in PRIVATE_FIELDS:
        if field in keys:
            errors.append(f'不得出现私有账户字段 {field}')
    return errors


def ensure_forecast(result):
    """Attach a provisional forecast derived from the same snapshot, once."""
    if isinstance(result.get('forecast'), dict):
        return result['forecast']
    import metrics as _metrics
    result['forecast'] = _metrics.derive_forecast(
        result['quotes'],
        benchmark=result.get('benchmark'),
        sector_groups=result.get('sector_groups'),
        sentiment=result.get('sentiment'),
        universe=result.get('universe'),
        observed_at=result.get('observed_at'),
        optional_evidence=result.get('optional_evidence'))
    return result['forecast']


def _breadth_line(breadth, label):
    if not isinstance(breadth, dict):
        return f'- {label}：N/A（无数据）'
    if breadth.get('up') is None or breadth.get('down') is None:
        return (f'- {label}：N/A（全市场口径未取得，不补 0；'
                f'观察池样本不作为市场宽度）')
    return (f"- {label}：上涨 {breadth.get('up')} / 下跌 {breadth.get('down')} / "
            f"平盘 {breadth.get('flat')}，分母 {breadth.get('denominator')}，"
            f"覆盖 {breadth.get('coverage')}，"
            f"来源时点 {breadth.get('observed_at') or '未知'}")


# ----------------------------------------------------------------------- markdown

def _num(value):
    return 'N/A' if value is None else f'{value:g}'


def _degraded_line(result):
    cause = render_degraded_cause(result)
    if cause == 'observed':
        return ('时点标记：诊断（degraded=true）——供应商观测时间不早于 09:30，'
                '产物是收盘后的回看，不作为竞价前推送')
    if cause == 'assembly':
        return ('时点标记：诊断（degraded=true）——响应组装时间不早于 09:30，'
                '组装时间不能证明竞价快照的观测时点，不作为竞价前推送')
    if cause == 'run':
        return ('时点标记：诊断（degraded=true）——本次运行不早于 09:30 启动，'
                '产物是收盘后的回看，不作为竞价前推送')
    if cause == 'ready':
        return ('时点标记：诊断（degraded=true）——产物就绪不早于 09:30，'
                '错过首报窗口，不作为竞价前推送')
    return '时点标记：竞价 final（degraded=false）——观测/组装/运行/就绪均早于 09:30'


def render_degraded_cause(result):
    observed = result.get('observed_at')
    return degraded_cause(
        dt.datetime.fromisoformat(observed) if observed else None,
        dt.datetime.fromisoformat(result['assembled_at']),
        dt.datetime.fromisoformat(result['run_started_at']),
        dt.datetime.fromisoformat(result['artifact_ready_at']))


def _clock_text(value):
    return value if value else '未知'


def _provenance(result):
    request = result['request']
    observed = result.get('observed_at')
    lines = [
        f"目标交易日：{result['target_date']}",
        f"观测时间（observed_at）：{observed if observed else '未知（供应商未提供，仅声明目标日 final）'}",
        f"响应组装（assembled_at）：{result['assembled_at']}（接口返回时刻，不等于市场观测时间）",
        f"运行开始 / 产物就绪：{result['run_started_at']} / {result['artifact_ready_at']}",
        f"发送请求 / 服务端确认：{_clock_text(result.get('send_requested_at'))} / "
        f"{_clock_text(result.get('server_confirmed_at'))}",
        f"阶段 / 数据状态：{result['stage']} / {result['data_status']}",
        f"请求：{request['command']} --stage {request['stage']}，"
        f"{len(request['codes'])} 个标的，来源 {request['source']}",
        f"契约版本：{CONTRACT_VERSION}（schema_version={SCHEMA_VERSION}）",
    ]
    lines.append(_degraded_line(result))
    return lines


def _forecast_block(forecast):
    """Statement first, then the breadth split and the falsifiable conditions.

    Rendered as one contiguous block so Markdown and the message carry identical text.
    """
    lines = [forecast['statement'],
             _breadth_line(forecast.get('market_breadth'), '全市场宽度').lstrip('- '),
             _breadth_line(forecast.get('sample_breadth'), '观察池样本宽度').lstrip('- ')]
    for label, key in (('关键条件', 'conditions'), ('支持证据', 'support'),
                       ('反向证据', 'counter'), ('09:35 复核点', 'recheck_0935')):
        lines.append(f'{label}：')
        lines += [f'  - {item}' for item in forecast.get(key) or []]
    return lines


def _section_quotes(quotes):
    lines = [f'## {SECTIONS[0]}',
             '',
             '| 代码 | 名称 | 竞价价格 | 涨跌幅% | 量比 | 竞价量 | 竞价额 | 未匹配量 | 开盘分档 | 量比分档 |',
             '| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |']
    for quote in quotes:
        derived = quote.get('derived') or {}
        lines.append('| {} | {} | {} | {} | {} | {} | {} | {} | {} | {} |'.format(
            quote.get('thscode'), quote.get('name') or 'N/A',
            _num(quote.get('auction_price')), _num(quote.get('auction_pct')),
            _num(quote.get('auction_volume_ratio')), _num(quote.get('auction_volume')),
            _num(quote.get('auction_amount')), _num(quote.get('auction_unmatched')),
            derived.get('pct_bucket') or 'N/A', derived.get('volume_ratio_bucket') or 'N/A'))
    return lines + ['']


def _section_indices(indices):
    """主要指数参考点位：没有竞价撮合价，缺数写 N/A，观测时间未知即未知。"""
    lines = [f'## {SECTIONS[1]}', '']
    if not indices:
        return lines + ['- 未取得指数快照，保持 N/A（不补 0）', '']
    for item in indices.get('items') or []:
        lines.append(f"- {item.get('name') or 'N/A'}（{item.get('thscode')}）："
                     f"点位 {_num(item.get('level'))}，"
                     f"对前收 {_num(item.get('pct'))}%，"
                     f"前收 {_num(item.get('reference_close'))}")
    lines += [
        f"- 来源：{indices.get('source') or 'N/A'}",
        f"- 响应组装：{_clock_text(indices.get('assembled_at'))}；"
        f"市场观测：{_clock_text(indices.get('observed_at'))}",
        f"- 口径：{indices.get('caliber') or 'N/A'}",
    ]
    return lines + ['']


def _section_sectors(groups):
    lines = [f'## {SECTIONS[2]}', '']
    if not groups:
        return lines + ['- 无分组数据', '']
    for group in groups:
        roles = '、'.join(group.get('roles') or []) or '无'
        lines.append(f"- {group['label']}：{group['count']} 只，均值 "
                     f"{_num(group.get('mean_pct'))}%，涨停价开盘 "
                     f"{group['limit_up_price_open']} 只，角色 {roles}")
        for member in group.get('members') or []:
            lines.append(f"  - {member.get('thscode')} {member.get('name') or 'N/A'} "
                         f"{_num(member.get('auction_pct'))}%")
    return lines + ['']


def _section_sentiment(sentiment):
    distribution = sentiment.get('open_distribution') or {}
    buckets = {name: distribution.get(name) or {} for name in SENTIMENT_BUCKETS}
    ratio_buckets = sentiment.get('volume_ratio_buckets') or {}
    lines = [f'## {SECTIONS[3]}', '',
             f"- 样本 {sentiment.get('sample_size')} 只（有涨跌幅 "
             f"{sentiment.get('priced_sample_size')} 只，缺失 "
             f"{sentiment.get('missing_pct_count')} 只）"]
    for name in SENTIMENT_BUCKETS:
        entry = buckets[name]
        lines.append(f"- {name}：{entry.get('count')} 只，占比 {_num(entry.get('ratio'))}")
    names = buckets['limit_up_price_open'].get('names') or []
    if names:
        lines.append('- 涨停价开盘名单：' + '、'.join(
            f"{row.get('thscode')} {row.get('name') or 'N/A'} "
            f"{_num(row.get('auction_pct'))}%" for row in names))
    lines.append(f"- 均值 {_num(sentiment.get('mean_pct'))}%，"
                 f"中位数 {_num(sentiment.get('median_pct'))}%")
    lines.append('- 量比分档：' + '、'.join(
        f'{label} {ratio_buckets.get(label)} 只' for label in VOLUME_BUCKETS))
    thresholds = sentiment.get('thresholds') or {}
    lines.append(f"- 阈值：涨停价开盘按 {_num(thresholds.get('limit_up_price_open_pct'))}% "
                 f"近似；量比档 {thresholds.get('volume_ratio_edges')}；"
                 f"calibration={thresholds.get('calibration')}")
    lines.append(f"- 口径：{thresholds.get('note')}")
    return lines + ['']


def _ladder_lines(ladder):
    """Prior-day 连板高度 / 梯队计数 / 延续率, context only, gaps when absent."""
    if not ladder:
        return ['- 连板梯队：未取得前一日梯队（见缺口），不编造连板高度']
    continuation = ladder.get('continuation') or {}
    height = ladder.get('max_board_num')
    tiers = '、'.join(f"{tier} {count}" for tier, count in ladder.get('tier_counts').items())
    rate = continuation.get('rate')
    observed = continuation.get('observed')
    lines = [
        f"- 连板高度：{'N/A' if height is None else str(height) + ' 板'}"
        f"（{ladder.get('date')}，样本 {ladder.get('entry_count')} 只）",
        f'- 梯队计数：{tiers}',
        ('- 延续率：N/A（无已观测的 seal_nextday，见缺口）' if rate is None else
         f"- 延续率：{continuation.get('sealed')}/{observed} = {rate:g}"
         f"（seal_nextday 为 true 的占比，首板/连板延续的近似代理）"),
        f"- 连板口径：calibration={ladder.get('calibration')}；{ladder.get('note')}",
    ]
    return lines


def _section_benchmark(benchmark):
    lines = [f'## {SECTIONS[4]}', '']
    if not benchmark:
        return lines + ['- 未取得前一日基准（见缺口），不编造基线', '']
    tags = '、'.join(f"{row.get('tag')} {row.get('count')}"
                    for row in benchmark.get('tags') or []) or '无'
    lines += [
        f"- 请求日 / 返回日：{benchmark.get('requested_date')} / {benchmark.get('date')}",
        f"- 样本：{benchmark.get('item_count')} 条；角色 {benchmark.get('role')}",
        f'- 标签：{tags}',
        f"- 口径：{benchmark.get('note')}",
    ]
    lines += _ladder_lines(benchmark.get('ladder'))
    return lines + ['']


def _section_anchors(anchors):
    lines = [f'## {SECTIONS[5]}', '']
    if not anchors:
        return lines + ['- 无复核锚点', '']
    for anchor in anchors:
        lines.append(f"- [{anchor.get('kind')}] {anchor.get('text')}")
    return lines + ['以上为人工核验条件，脚本不给结论。', '']


def _amount_text(value, unit, prefix='成交额'):
    """金额单位核实才给出可读数字，否则 N/A；不用科学计数法糊过去。"""
    if unit != 'yuan' or not _is_number(value):
        return f'{prefix} N/A（金额单位未核实）'
    if value >= 1e8:
        return f'{prefix} {value / 1e8:.2f} 亿'
    if value >= 1e4:
        return f'{prefix} {value / 1e4:.2f} 万'
    return f'{prefix} {value:g} 元'


def _holding_line(item):
    """One holding line: price/pct/amount/ratio/turnover, N/A when a field is missing."""
    amount = _amount_text(item.get('auction_amount'), item.get('amount_unit'))
    unmatched = (f"{_num(item.get('auction_unmatched'))}（原值，符号/单位未核实）"
                 if item.get('auction_unmatched') is not None
                 else 'N/A（未返回）')
    return (f"{item.get('thscode')} {item.get('name') or 'N/A'}："
            f"竞价 {_num(item.get('auction_price'))}，"
            f"涨跌幅 {_num(item.get('auction_pct'))}%，"
            f"{amount}，"
            f"量比 {_num(item.get('auction_volume_ratio'))}，"
            f"换手率 {_num(item.get('auction_turnover_pct'))}%，"
            f"未匹配量 {unmatched}，"
            f"相对昨日 N/A（口径未核实）")


def _section_holdings(note):
    lines = [f'## {SECTIONS[6]}', '']
    if not note:
        return lines + ['- 未启用：本次为显式 --codes 运行，未读取任何持仓来源', '']
    source = note.get('source') or '无可用读取器（详见缺口）'
    lines.append(f"- 来源：{source}；coverage={note.get('coverage')}"
                 f"（不推断持仓完整度）")
    lines.append(f"- 脱敏代码：{note.get('codes')} 只（只输出 6 位代码与计数，"
                 f"不输出数量/成本/市值/盈亏）")
    evidence = '，'.join(
        f'{key}={value}' for key, value in sorted((note.get('freshness') or {}).items())
        if isinstance(value, (str, int, float, bool)))
    if evidence:
        lines.append(f'- 快照证据：{evidence}')
    freshness = note.get('freshness') or {}
    lines.append(f"- 来源时点 {freshness.get('source_time') or '未知'}；发布时点 "
                 f"{freshness.get('published_at') or '未知'}；coverage={note.get('coverage')}"
                 f"（覆盖 unknown，不推断持仓完整度）")
    for item in note.get('items') or []:
        lines.append('- ' + _holding_line(item))
    if note.get('mismatch'):
        mismatch = note['mismatch']
        lines.append(f"- 持仓不一致（status=unknown）：watchlist 独有 "
                     f"{'、'.join(mismatch.get('only_in_watchlist') or []) or '无'}；"
                     f"读取器独有 "
                     f"{'、'.join(mismatch.get('only_in_reader') or []) or '无'}")
    stats = [f'{metric} n={row.get("n")} min={_num(row.get("min"))} '
             f'median={_num(row.get("median"))} max={_num(row.get("max"))}'
             for metric, row in sorted((note.get('distribution') or {}).items())
             if isinstance(row, dict) and row.get('n')]
    if stats:
        lines.append('- 竞价分布：' + '；'.join(stats))
    if note.get('missing_quotes'):
        lines.append('- 无竞价数据：' + '、'.join(note['missing_quotes']))
    return lines + ['']


def _threshold_text(distance):
    if not distance:
        return '无可识别的结构化阈值（交人工核验，不猜测止损位）'
    if distance.get('price') is None:
        return '未取得竞价价，距离 N/A（收盘待验证）'
    return (f"冻结 {distance.get('op')} {_num(distance.get('value'))} → 偏离 "
            f"{_num(distance.get('distance_abs'))}（{_num(distance.get('distance_pct'))}%），"
            f"收盘待验证")


def _watchlist_line(member):
    text = (f"{member.get('thscode')} {member.get('name') or 'N/A'}"
            f"（{member.get('direction') or '无方向'}）："
            f"竞价 {_num(member.get('auction_price'))}"
            f"（{_num(member.get('auction_pct'))}%），"
            f"{_amount_text(member.get('auction_amount'), member.get('amount_unit'))}，"
            f"量比 {_num(member.get('auction_volume_ratio'))}；"
            f"{_threshold_text(member.get('threshold_distance'))}")
    if not member.get('threshold'):
        condition = (member.get('condition_text') or '').strip()
        if condition:
            text += f"；冻结条件：{condition[:40]}（人工核验）"
        if member.get('invalidation_text'):
            text += f"；失效条件：{member['invalidation_text'][:30]}（保留原文）"
    return text


def _group_lines(groups, direction_entries):
    lines = []
    for group in groups or []:
        if not group.get('count'):
            continue
        lines.append(f"{group['label']}（{group['count']}）")
        lines += [_watchlist_line(member) for member in group.get('members') or []]
    for entry in direction_entries or []:
        lines.append(f"方向级未纳入竞价：{entry.get('label')}（用途 {entry.get('purpose')}，"
                     f"无个股代码，不代表板块宽度）")
    return lines


def _section_watchlist(result):
    lines = [f'## {SECTIONS[7]}', '']
    groups = result.get('watchlist_groups')
    if not groups:
        return lines + ['- 未启用：本次为显式 --codes 运行，无观察池分组', '']
    lines += [f'- {line}' for line in _group_lines(groups, result.get('direction_entries'))]
    lines.append(f'- 口径：{WATCHLIST_NOTE}；收盘条件一律 pending，不在竞价阶段定性。')
    return lines + ['']


def _section_gaps(gaps):
    lines = [f'## {SECTIONS[8]}', '']
    if not gaps:
        return lines + ['- 无', '']
    return lines + [f'- {gap}' for gap in gaps] + ['']


def _section_footer():
    return [f'## {SECTIONS[9]}', '',
            f'- 数据源：{SOURCE_NOTE}',
            '- 口径：所有数字可用本文件 auction.json 的 quotes 复算；分档阈值为描述性，'
            '未校准、未回测，仅作人工核验线索',
            '- 时点：观测时间未知时只声明目标日 final，不用组装时间冒充；任何时点不早于 09:30 的产物只作回看留档，不发送',
            f'- 免责声明：{DISCLAIMER}', '']


def render_markdown(result):
    """auction.md: provenance header, every result block, no conclusion."""
    gate_contamination(result)
    forecast = ensure_forecast(result)
    lines = [f"# A 股集合竞价快照 {result['target_date']}"]
    lines += _forecast_block(forecast)
    lines.append('')
    lines += [f'- {line}' for line in _provenance(result)]
    lines.append('')
    lines += _section_quotes(result['quotes'])
    lines += _section_indices(result.get('indices'))
    lines += _section_sectors(result['sector_groups'])
    lines += _section_sentiment(result['sentiment'])
    lines += _section_benchmark(result['benchmark'])
    lines += _section_anchors(result['recheck_anchors'])
    lines += _section_holdings(result['holdings_note'])
    lines += _section_watchlist(result)
    lines += _section_gaps(result['gaps'])
    lines += _section_footer()
    text = '\n'.join(lines).rstrip() + '\n'
    gate_wording(text)
    return text


# ------------------------------------------------------------------------ message

def _message_quotes(quotes):
    lines = [MESSAGE_SECTIONS[0]]
    for quote in quotes:
        lines.append('{} {} 竞价 {}，涨跌幅 {}%，量比 {}'.format(
            quote.get('thscode'), quote.get('name') or 'N/A',
            _num(quote.get('auction_price')), _num(quote.get('auction_pct')),
            _num(quote.get('auction_volume_ratio'))))
    return lines


def _message_indices(indices):
    if not indices:
        return ['未取得指数快照，保持 N/A']
    lines = []
    for item in indices.get('items') or []:
        lines.append(f"{item.get('name') or 'N/A'} {_num(item.get('level'))}，"
                     f"对前收 {_num(item.get('pct'))}%")
    lines.append(f"来源：{indices.get('source') or 'N/A'}；响应组装 "
                 f"{_clock_text(indices.get('assembled_at'))}；市场观测 "
                 f"{_clock_text(indices.get('observed_at'))}")
    lines.append(f"口径：{indices.get('caliber') or 'N/A'}")
    return lines


def _message_ladder(ladder):
    """One plain-text line for the prior-day 连板 baseline; never a zero when absent."""
    if not ladder:
        return '连板梯队：未取得（见缺口）'
    continuation = ladder.get('continuation') or {}
    height = ladder.get('max_board_num')
    rate = continuation.get('rate')
    text = (f"连板高度 {'N/A' if height is None else str(height) + ' 板'}"
            f"（{ladder.get('date')}）")
    if rate is None:
        return f'{text}，延续率 N/A（仅作对照）'
    return (f"{text}，延续 {continuation.get('sealed')}/{continuation.get('observed')}"
            f" = {rate:g}（仅作对照）")


def _message_holdings(note):
    lines = []
    if not note:
        return ['未启用（显式 --codes 运行）']
    lines.append(f"来源 {note.get('source') or '无可用读取器'}，"
                 f"coverage={note.get('coverage')}，脱敏代码 {note.get('codes')} 只")
    freshness = note.get('freshness') or {}
    lines.append(f"来源时点 {freshness.get('source_time') or '未知'}；"
                 f"发布时点 {freshness.get('published_at') or '未知'}")
    for item in note.get('items') or []:
        lines.append(_holding_line(item))
    if note.get('mismatch'):
        mismatch = note['mismatch']
        lines.append(f"持仓不一致（unknown）：watchlist 独有 "
                     f"{'、'.join(mismatch.get('only_in_watchlist') or []) or '无'}；"
                     f"读取器独有 {'、'.join(mismatch.get('only_in_reader') or []) or '无'}")
    if note.get('missing_quotes'):
        lines.append('无竞价数据：' + '、'.join(note['missing_quotes']))
    return lines


def _message_watchlist(result):
    groups = result.get('watchlist_groups')
    if not groups:
        return _message_quotes(result['quotes'])[1:]
    return _group_lines(groups, result.get('direction_entries')) or ['无观察池样本']


def _message_sectors(groups):
    if not groups:
        return ['无分组数据']
    return [f"{group['label']} {group['count']} 只，均值 {_num(group.get('mean_pct'))}%"
            for group in groups]


def _message_sentiment(sentiment):
    distribution = sentiment.get('open_distribution') or {}
    return ['样本 {} 只；涨停价开盘 {}，高开 {}，平开 {}，低开 {}'.format(
                sentiment.get('sample_size'),
                (distribution.get('limit_up_price_open') or {}).get('count'),
                (distribution.get('high_open') or {}).get('count'),
                (distribution.get('flat_open') or {}).get('count'),
                (distribution.get('low_open') or {}).get('count')),
            f"均值 {_num(sentiment.get('mean_pct'))}%，"
            f"中位数 {_num(sentiment.get('median_pct'))}%"]


def _message_benchmark(benchmark):
    if not benchmark:
        return ['未取得（见缺口）']
    return [f"{benchmark.get('date')}，{benchmark.get('item_count')} 条（仅作对照）",
            _message_ladder(benchmark.get('ladder'))]


def _message_anchors(anchors):
    if not anchors:
        return ['无复核锚点']
    return [f"{index}. {anchor.get('text')}" for index, anchor in enumerate(anchors, 1)]


LOCAL_PATH = re.compile(r'(?<![\w])/(?:[\w.\-]+/)+[\w.\-]+')


def _no_local_paths(text):
    """卡片不暴露本机绝对路径；底稿保留完整来源。"""
    return LOCAL_PATH.sub('<本机路径>', text)


def _message_gaps(gaps):
    if not gaps:
        return ['无']
    return [f'{index}. {_no_local_paths(gap)}' for index, gap in enumerate(gaps, 1)]


MATERIAL_GAP_TOKENS = ('指数', '持仓', '口径', '方向', '宽度', '超预算', '截断',
                       '未返回竞价数据', '不一致')


def _material_gaps(gaps):
    """卡片只留影响解读的缺口；完整缺口仍在 auction.md 与 auction.json。"""
    kept = [gap for gap in gaps or [] if any(token in gap for token in MATERIAL_GAP_TOKENS)]
    return kept or ['无影响解读的缺口（其余见底稿 auction.md）']


def _message_recheck(result):
    """9:35 复核点：有证据的结构化条件 + 异常样本，去重后最多 5 条。"""
    forecast = result.get('forecast') or {}
    anchors = [anchor.get('text') for anchor in result.get('recheck_anchors') or []
               if anchor.get('text')]
    points = list(forecast.get('recheck_0935') or []) + anchors
    unique = list(dict.fromkeys(points))[:5]
    return [f'{index}. {text}' for index, text in enumerate(unique, 1)] or ['无复核点']


def _time_summary(result):
    """卡片只留一行时点摘要；完整时点索引在 auction.md。"""
    observed = result.get('observed_at')
    return [f"目标交易日 {result['target_date']}；观测时间 "
            f"{observed if observed else '未知（供应商未提供）'}；响应组装 "
            f"{result['assembled_at']}；契约 {CONTRACT_VERSION}",
            _degraded_line(result)]


def message_blocks(result):
    """Card/message blocks in reading order: market, holdings, pool, recheck, gaps.

    The full ledger stays in auction.md/auction.json; the card drops the repeated
    sentiment/baseline/sector detail and the full clock index, and keeps one line of
    timeline plus a detail-entry notice (never a local absolute path).
    """
    gate_contamination(result)
    forecast = ensure_forecast(result)
    forecast_lines = _forecast_block(forecast)
    sources = (result.get('premarket_context') or {}).get('sources') or {}
    for kind, label in (('review', '昨夜基线'), ('briefing', '早报变量')):
        summary = (sources.get(kind) or {}).get('summary')
        if summary:
            forecast_lines.append(f'{label}：{summary}（与竞价证据分列，待人工核验）')
    return [
        {'label': None, 'card': None, 'break_before': False,
         'lines': [f"A 股集合竞价速报 {result['target_date']}"]},
        {'label': None, 'card': CARD_SECTIONS[0], 'break_before': False,
         'lines': forecast_lines[:1]},
        {'label': None, 'card': CARD_SECTIONS[1], 'break_before': False,
         'lines': forecast_lines[1:]},
        {'label': MESSAGE_SECTIONS[0], 'card': CARD_SECTIONS[2], 'break_before': True,
         'lines': _message_indices(result.get('indices'))},
        {'label': MESSAGE_SECTIONS[1], 'card': CARD_SECTIONS[3], 'break_before': True,
         'lines': _message_holdings(result['holdings_note'])},
        {'label': MESSAGE_SECTIONS[2], 'card': CARD_SECTIONS[4], 'break_before': True,
         'lines': _message_watchlist(result)},
        {'label': MESSAGE_SECTIONS[3], 'card': CARD_SECTIONS[5], 'break_before': True,
         'lines': _message_recheck(result)},
        {'label': MESSAGE_SECTIONS[4], 'card': CARD_SECTIONS[6], 'break_before': True,
         'lines': _message_gaps(_material_gaps(result['gaps']))},
        {'label': None, 'card': None, 'break_before': True,
         'lines': _time_summary(result)
                  + [f'数据源：{SOURCE_NOTE}', DISCLAIMER, DETAIL_NOTE]},
    ]


def render_message(result):
    """Feishu plain-text fallback body: no emoji, no pipes, no backticks."""
    lines = []
    for block in message_blocks(result):
        if block['break_before'] and lines:
            lines.append('')
        if block['label']:
            lines.append(block['label'])
        lines += block['lines']
    text = '\n'.join(lines).rstrip() + '\n'
    gate_wording(text)
    return text


# ---------------------------------------------------------------------- artifacts

def artifacts(result):
    """Both artifact texts after every gate; raises ContractError instead of emitting."""
    gate_contamination(result)
    errors = validate_auction(result)
    if errors:
        raise ContractError('contract-invalid',
                            '产物不符合 OUTPUT_CONTRACT.md：' + '；'.join(errors[:5]))
    return {
        'auction.json': json.dumps(result, ensure_ascii=False, indent=2) + '\n',
        'auction.md': render_markdown(result),
    }


def main(argv=None):
    parser = argparse.ArgumentParser(
        description='校验 auction.json 是否满足 OUTPUT_CONTRACT.md（T7 CI 可复用）')
    parser.add_argument('--validate', required=True, metavar='PATH', help='auction.json 路径')
    args = parser.parse_args(argv)
    path = Path(args.validate)
    try:
        payload = json.loads(path.read_text(encoding='utf-8'))
    except (OSError, ValueError) as exc:
        print(f'invalid: {path}: {exc}', file=sys.stderr)
        return 1
    errors = validate_auction(payload)
    if errors:
        for error in errors:
            print(f'error: {error}', file=sys.stderr)
        return 1
    print(json.dumps({'ok': True, 'contract_version': CONTRACT_VERSION,
                      'schema_version': SCHEMA_VERSION}, ensure_ascii=False))
    return 0


if __name__ == '__main__':
    sys.exit(main())
