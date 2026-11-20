"""Holdings leg: ordered local readers, each masked to 6-digit codes at its boundary.

Order: portfolio-sync's documented JSON read surface (exact date, else the
latest snapshot not after the target day) -> the latest_holdings snapshot under
INVESTRAG_ROOT -> the watchlist holdings ids already assembled by
the universe. Ledger internals and Supabase credentials are never touched, and
coverage is always reported as "unknown".
"""
import json
import statistics
import subprocess
import sys
from pathlib import Path

import universe

SKILL_DIR = Path(__file__).resolve().parents[1]
COLLECTOR = SKILL_DIR.parent / 'portfolio-sync' / 'scripts' / 'portfolio_collector.py'
LATEST = SKILL_DIR.parent / 'portfolio-sync' / 'scripts' / 'get_latest_holdings.py'
DAILY = Path('01_sources/research/daily')
TIMEOUT_SECONDS = 5
METRICS = ('auction_pct', 'auction_volume_ratio')
# 逐只展示的竞价字段；缺字段与真实 0 必须可区分，前者写 null 并进 missing_fields。
ITEM_FIELDS = ('auction_price', 'auction_pct', 'auction_amount', 'auction_volume_ratio',
               'auction_turnover_pct', 'auction_unmatched')
# 供应商未给字段口径（分子/分母/单位未核实）：一律 N/A，不由名称推断成交额占比。
YESTERDAY_CALIBER = 'unverified'
UNMATCHED_CALIBER = 'raw-unverified'
CALIBER_GAP = ('持仓相对昨日指标口径未核实（auction_yesterday_ratio_pct 的分子/分母/单位未由'
               '供应商契约确认），保持 N/A；未匹配量只保留原值，不推断买卖方向或封单金额')


class HoldingsError(Exception):
    """One reader could not answer; the caller records a gap and tries the next."""


def _run(command):
    """The only subprocess seam: documented JSON surface, never ledger internals."""
    return subprocess.run(command, text=True, capture_output=True,
                          timeout=TIMEOUT_SECONDS)


def _scalar(value):
    """Freshness evidence must never smuggle a nested private payload through."""
    return value if isinstance(value, (str, int, float, bool)) or value is None else None


def mask_positions(positions):
    """Project positions to {thscode,ticker,name}; read no field but code and name."""
    if not isinstance(positions, list):
        return []
    entries = []
    for item in positions:
        raw = item.get('code') if isinstance(item, dict) else item
        normalized = universe.normalize(raw)
        if normalized is None:
            continue
        thscode, ticker = normalized
        name = item.get('name') if isinstance(item, dict) else None
        entries.append({'thscode': thscode, 'ticker': ticker,
                        'name': name if isinstance(name, str) else None})
    return entries


def _dedupe(entries):
    merged = {}
    for entry in entries:
        kept = merged.setdefault(entry['thscode'], entry)
        kept['name'] = kept['name'] or entry['name']
    return list(merged.values())


def from_portfolio_sync(target):
    """portfolio_collector.py snapshots --date D, JSON stdout only."""
    if not COLLECTOR.is_file():
        raise HoldingsError(f'portfolio-sync 未安装: {COLLECTOR}')
    command = [sys.executable, str(COLLECTOR), 'snapshots', '--date', target]
    try:
        completed = _run(command)
    except (OSError, subprocess.SubprocessError) as exc:
        raise HoldingsError(f'portfolio-sync 调用失败: {type(exc).__name__}') from None
    if completed.returncode != 0:
        # stdout/stderr are never echoed: they may carry private ledger content.
        raise HoldingsError(f'portfolio-sync 退出码 {completed.returncode}')
    try:
        payload = json.loads(completed.stdout)
    except (TypeError, ValueError):
        raise HoldingsError('portfolio-sync 输出不是 JSON') from None
    if not isinstance(payload, dict):
        raise HoldingsError('portfolio-sync 输出结构不符合契约')
    snapshots = [item for item in payload.get('snapshots') or []
                 if isinstance(item, dict) and item.get('date') == target]
    if not snapshots:
        raise HoldingsError(f'portfolio-sync 无 {target} 的持仓快照')
    chosen = max(snapshots, key=lambda item: str(item.get('fetched_at') or ''))
    entries = _dedupe([entry for item in snapshots
                       for entry in mask_positions(item.get('positions'))])
    if not entries:
        raise HoldingsError('portfolio-sync 快照无可识别证券代码')
    evidence = {
        'status': _scalar(payload.get('status')),
        'snapshots': len(snapshots),
        'date': _scalar(chosen.get('date')),
        'provenance': _scalar(chosen.get('provenance')),
        'date_confirmed': _scalar(chosen.get('date_confirmed')),
        'completeness': _scalar(chosen.get('completeness')),
        'verification_status': _scalar(chosen.get('verification_status')),
        'source_time': _scalar(chosen.get('source_time')),
        'fetched_at': _scalar(chosen.get('fetched_at')),
    }
    return entries, evidence


def from_portfolio_latest(target):
    """最近一份 <= 目标日的快照：盘前用的就是上一交易日收盘持仓。"""
    if not LATEST.is_file():
        raise HoldingsError(f'portfolio-sync 缺少 latest 读取器: {LATEST}')
    try:
        completed = _run([sys.executable, str(LATEST)])
    except (OSError, subprocess.SubprocessError) as exc:
        raise HoldingsError(f'portfolio-sync latest 调用失败: {type(exc).__name__}') from None
    if completed.returncode != 0:
        raise HoldingsError(f'portfolio-sync latest 退出码 {completed.returncode}')
    try:
        payload = json.loads(completed.stdout)
    except (TypeError, ValueError):
        raise HoldingsError('portfolio-sync latest 输出不是 JSON') from None
    if not isinstance(payload, dict):
        raise HoldingsError('portfolio-sync latest 输出结构不符合契约')
    date = payload.get('date')
    if not isinstance(date, str) or date > target:
        raise HoldingsError(f'portfolio-sync 无 <= {target} 的持仓快照')
    entries = _dedupe(mask_positions(payload.get('positions')))
    if not entries:
        raise HoldingsError('portfolio-sync latest 快照无可识别证券代码')
    evidence = {
        'status': _scalar(payload.get('status')),
        'date': date,
        'matches_target': date == target,
        'source_time': _scalar(payload.get('source_time')),
        'source': _scalar(payload.get('source')),
    }
    return entries, evidence


def from_latest_holdings(target):
    """<INVESTRAG_ROOT>/01_sources/research/daily/latest_holdings.json, masked on read."""
    path = universe.root() / DAILY / 'latest_holdings.json'
    try:
        data = json.loads(path.read_text(encoding='utf-8'))
    except (OSError, ValueError) as exc:
        raise HoldingsError(f'{path} 不可读: {type(exc).__name__}') from None
    if not isinstance(data, dict):
        raise HoldingsError(f'{path} 顶层不是对象')
    entries = _dedupe(mask_positions(data.get('positions_raw')))
    if not entries:
        raise HoldingsError(f'{path} 无可识别持仓代码')
    evidence = {
        'date': _scalar(data.get('date')),
        'matches_target': data.get('date') == target,
        'generated_at': _scalar(data.get('generated_at')),
        'source': _scalar(data.get('source')),
        'snapshot_date_confirmed': _scalar(data.get('snapshot_date_confirmed')),
        'positions': len(entries),
    }
    return entries, evidence


def from_watchlist(target, assembled=None):
    """The deidentified holdings ids T2 already loaded; no private read at all."""
    rows = [row for row in (assembled or {}).get('universe') or []
            if 'holdings' in (row.get('source_roles') or [])]
    if not rows:
        raise HoldingsError('watchlist 无 holdings 代码')
    entries = _dedupe([{'thscode': row['thscode'], 'ticker': row.get('ticker'),
                        'name': row.get('name')} for row in rows])
    source = (assembled or {}).get('source') or {}
    evidence = {
        'path': _scalar(source.get('path')),
        'target_trade_date': _scalar(source.get('target_trade_date')),
        'matched': _scalar(source.get('matched')),
        'positions': len(entries),
    }
    return entries, evidence


def read(target, assembled=None, allow_subprocess=True):
    """First reader that answers wins; every failure is a gap, never an exception."""
    gaps = []
    readers = [('portfolio-sync', from_portfolio_sync),
               ('portfolio-sync-latest', from_portfolio_latest),
               ('latest_holdings', from_latest_holdings)]
    if assembled is not None:
        readers.append(('watchlist', lambda target: from_watchlist(target, assembled)))
    for kind, reader in readers:
        if kind.startswith('portfolio-sync') and not allow_subprocess:
            continue
        try:
            entries, evidence = reader(target)
        except HoldingsError as exc:
            gaps.append(f'持仓腿 {kind} 不可用: {exc}')
            continue
        return entries, evidence, kind, gaps
    gaps.append('持仓腿无可用来源，已跳过持仓联动（覆盖率 unknown）')
    return [], {}, None, gaps


def _stats(values):
    if not values:
        return None
    return {'n': len(values), 'min': min(values),
            'median': statistics.median(values), 'max': max(values)}


def _units(quote):
    """单位只读核验：amount ≈ price × volume × 100 成立才声明元/手，否则 N/A。"""
    price, volume, amount = (quote.get('auction_price'), quote.get('auction_volume'),
                             quote.get('auction_amount'))
    if not all(isinstance(value, (int, float)) and not isinstance(value, bool) and value > 0
               for value in (price, volume, amount)):
        return {'amount_unit': None, 'volume_unit': None}
    expected = price * volume * 100
    if abs(amount - expected) <= max(1.0, abs(amount) * 0.02):
        return {'amount_unit': 'yuan', 'volume_unit': 'hand'}
    return {'amount_unit': None, 'volume_unit': None}


def _items(entries, by_code):
    """Per-holding auction facts; a missing quote is nulls plus listed fields, not zeros."""
    items = []
    for entry in sorted(entries, key=lambda row: row['thscode']):
        quote = by_code.get(entry['thscode']) or {}
        item = {'thscode': entry['thscode'], 'name': entry['name'] or quote.get('name')}
        missing = []
        for field in ITEM_FIELDS:
            value = quote.get(field)
            if isinstance(value, (int, float)) and not isinstance(value, bool):
                item[field] = value
            else:
                item[field] = None
                missing.append(field)
        # 原值可留，方向与含义不可推断；相对昨日指标口径未核实，恒为 null。
        item.update(_units(quote))
        item['unmatched_caliber'] = UNMATCHED_CALIBER
        item['yesterday_ratio'] = None
        item['yesterday_caliber'] = YESTERDAY_CALIBER
        item['missing_fields'] = missing
        items.append(item)
    return items


def _mismatch(entries, assembled):
    """Watchlist 持仓代码与读取器结果的差异；不一致即 unknown，不静默取其一。"""
    declared = sorted(row['thscode'] for row in (assembled or {}).get('universe') or []
                      if 'holdings' in (row.get('source_roles') or []))
    if not declared:
        return None
    read = sorted(entry['thscode'] for entry in entries)
    only_watchlist = [code for code in declared if code not in read]
    only_reader = [code for code in read if code not in declared]
    if not only_watchlist and not only_reader:
        return None
    return {'status': 'unknown', 'only_in_watchlist': only_watchlist,
            'only_in_reader': only_reader}


def analyze(target, quotes, assembled=None, allow_subprocess=True, preloaded=None):
    """Build the holdings_note block: masked codes plus per-holding auction facts."""
    if preloaded is not None:
        entries, evidence, kind, gaps = preloaded
    else:
        entries, evidence, kind, gaps = read(target, assembled, allow_subprocess)
    by_code = {quote.get('thscode'): quote for quote in quotes}
    items = _items(entries, by_code)
    series = {metric: [] for metric in METRICS}
    missing = []
    for entry in entries:
        quote = by_code.get(entry['thscode'])
        if quote is None:
            missing.append(entry['thscode'])
            continue
        for metric in METRICS:
            value = quote.get(metric)
            if isinstance(value, (int, float)) and not isinstance(value, bool):
                series[metric].append(value)
    mismatch = _mismatch(entries, assembled)
    # 口径缺口在前，读取器失败在后：最后一条仍是「为何没有持仓来源」。
    gaps = [CALIBER_GAP] + list(gaps)
    if mismatch:
        gaps.append(
            f"持仓不一致: watchlist 独有 {mismatch['only_in_watchlist'] or '无'}，"
            f"读取器独有 {mismatch['only_in_reader'] or '无'}；覆盖记 unknown，不静默合并")
    freshness = dict(evidence)
    freshness.setdefault('source_time', None)
    freshness.setdefault('published_at', evidence.get('fetched_at') or evidence.get('generated_at'))
    note = {
        'source': kind,
        'coverage': 'unknown',
        'codes': len(entries),
        'freshness': freshness,
        'distribution': {metric: _stats(values) for metric, values in series.items()},
        'missing_quotes': missing,
        'items': items,
        'gaps': gaps,
    }
    if mismatch:
        note['mismatch'] = mismatch
    return note
