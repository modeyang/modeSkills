"""Code universe: watchlist four purposes -> deduped, ordered, capped thscode list.

The watchlist for target date D is the closed-loop file written after D-1 close,
so it lives under the *previous* trading day's directory and is found by its
`target_trade_date` field, never by the directory name.
"""
import json
import os
from datetime import datetime, time, timedelta, timezone
from pathlib import Path

DEFAULT_ROOT = Path.home() / 'INVESTRAG'
DAILY = Path('01_sources/research/daily')
# Fixed priority: decides the final order, the source_roles order, and what a cap drops.
PURPOSES = ('holdings', 'core_candidates', 'bellwether', 'risk')
# 6-digit prefix -> exchange. 920xxx is BSE (verified against symbol.search), so it
# must outrank the wider 9 -> SH bucket, or the code silently returns no quotes.
PREFIXES = (('920', 'BJ'), ('9', 'SH'), ('6', 'SH'), ('0', 'SZ'), ('3', 'SZ'),
            ('4', 'BJ'), ('8', 'BJ'))
CAP = 15
# 观察池可选的结构化冻结阈值：只读显式字段，**绝不从 condition 自由文本解析**。
THRESHOLD_KEYS = ('metric', 'op', 'value', 'window')
THRESHOLD_OPS = ('>=', '<=')
THRESHOLD_METRICS = ('close_price',)
# 方向级条目（无个股代码，如 'sector-白酒'）是观察池声明的合法输入，不是坏代码。
SECTOR_PREFIX = 'sector-'
CST = timezone(timedelta(hours=8))
# 发布/冻结是独立于生成的证据；created_at/updated_at 只说明生成或改写时间，
# 不能单独证明「09:25 前已按此版本发布」（#142 要求标缺口而非默认采信）。
EVIDENCE_FIELDS = ('published_at', 'frozen_at')
STAMP_FIELDS = ('created_at',) + EVIDENCE_FIELDS + ('updated_at',)


def root():
    """INVESTRAG_ROOT overrides the research root; no config file."""
    return Path(os.environ.get('INVESTRAG_ROOT') or DEFAULT_ROOT)


def normalize(value):
    """'600519' or '600519.SH' -> ('600519.SH', '600519'); None if not an A-share code."""
    if not isinstance(value, str):
        return None
    ticker, _, suffix = value.strip().upper().partition('.')
    if not (len(ticker) == 6 and ticker.isascii() and ticker.isdigit()):
        return None
    if suffix:
        return (f'{ticker}.{suffix}', ticker) if suffix in ('SH', 'SZ', 'BJ') else None
    for prefix, exchange in PREFIXES:
        if ticker.startswith(prefix):
            return f'{ticker}.{exchange}', ticker
    return None


def direction_label(value):
    """'sector-白酒' -> '白酒'（方向级，无个股）；其他值返回 None。"""
    if not isinstance(value, str):
        return None
    text = value.strip()
    if text[:len(SECTOR_PREFIX)].lower() != SECTOR_PREFIX:
        return None
    return text[len(SECTOR_PREFIX):].strip() or None


def _stamp(field, value):
    """Declared timestamp -> aware datetime; an unreadable value raises ValueError."""
    if not isinstance(value, str):
        raise ValueError(f'{field} 不是 ISO8601 字符串')
    try:
        stamp = datetime.fromisoformat(value)
    except ValueError:
        raise ValueError(f'{field} 不是 ISO8601 字符串: {value!r}') from None
    if stamp.tzinfo is None or stamp.utcoffset() is None:
        raise ValueError(f'{field} 缺少时区: {value}')
    return stamp


def declared_stamps(data):
    """[(field, aware datetime)] of declared timestamps; null or absent carries no evidence."""
    return [(field, _stamp(field, data[field]))
            for field in STAMP_FIELDS if data.get(field) is not None]


def find_watchlist(target_date, base=None, asof=None):
    """Select the latest provably published version before the target day's cutoff."""
    daily = (base or root()) / DAILY
    paths = sorted(daily.glob('*/watchlist*.json')) if daily.is_dir() else []
    gaps = []
    if not paths:
        return None, None, [f'watchlist 缺失: {daily}/*/watchlist*.json 无文件']
    cutoff = datetime.combine(datetime.fromisoformat(target_date).date(), time(9, 25),
                              tzinfo=CST)
    candidates = []
    mismatches = []
    for path in paths:
        try:
            data = json.loads(path.read_text(encoding='utf-8'))
        except (OSError, ValueError) as exc:
            gaps.append(f'watchlist 不可解析 {path}: {exc}')
            continue
        if not isinstance(data, dict):
            gaps.append(f'watchlist schema 冲突 {path}: 顶层不是对象')
            continue
        if data.get('target_trade_date') != target_date:
            mismatches.append((path, data.get('target_trade_date')))
            continue
        try:
            stamps = declared_stamps(data)
        except ValueError as exc:
            gaps.append(f'watchlist 时点无法确认 {path}: {exc}')
            continue
        fields = [field for field, _ in stamps]
        if not any(field in EVIDENCE_FIELDS for field in fields):
            gaps.append(f'watchlist 发布时点无法确认 {path}: 缺少 published_at/frozen_at，'
                        '生成/改写时间不能证明 09:25 前已发布')
            continue
        version_time = max(stamp for _, stamp in stamps)
        if version_time >= cutoff or (asof is not None and version_time > asof):
            gaps.append(f'watchlist 版本晚于准备时点或不早于 09:25，拒绝 {path}: '
                        f'{version_time.astimezone(CST).isoformat()}')
            continue
        candidates.append((version_time, path, data))
    if candidates:
        candidates.sort(key=lambda item: (item[0], str(item[1])))
        latest = candidates[-1][0]
        tied = [str(path) for version_time, path, _ in candidates if version_time == latest]
        if len(tied) > 1:
            gaps.append('watchlist 最新版本时点相同，无法确认版本先后: ' + ' / '.join(tied))
            return None, None, gaps
        _, path, data = candidates[-1]
        return path, data, gaps
    if mismatches:
        path, target = mismatches[-1]
        gaps.append(f'watchlist 未匹配目标日 {target_date}: {path} 的 target_trade_date={target}')
    return None, None, gaps


def _purpose_entries(data, purpose, gaps):
    """[(raw_code, name, direction, role)] of one purpose. Holdings exposes masked 6-digit ids only."""
    block = data.get(purpose)
    if purpose == 'holdings':
        ids = block.get('deidentified_security_ids') if isinstance(block, dict) else None
        if not isinstance(ids, list):
            gaps.append('持仓腿缺失: watchlist 无 holdings.deidentified_security_ids')
            return []
        return [(value, None, None, None, None) for value in ids]
    items = block.get('items') if isinstance(block, dict) else None
    if not isinstance(items, list):
        gaps.append(f'watchlist schema 冲突: 用途 {purpose} 缺少 items 列表')
        return []
    rows = []
    for item in items:
        if not isinstance(item, dict) or 'code' not in item:
            gaps.append(f'watchlist schema 冲突: 用途 {purpose} 有条目缺少 code')
            continue
        name = item.get('name')
        direction = item.get('direction')
        role = item.get('role')
        rows.append((item['code'], name if isinstance(name, str) else None,
                     direction if isinstance(direction, str) else None,
                     role if isinstance(role, str) else None, item))
    return rows


def _record_grouping(grouping, thscode, direction, role, gaps):
    """Direction/role lookup for T4 sector grouping; never guessed from names or quotes."""
    direction = direction.strip() if direction else ''
    if direction:
        known = grouping['directions'].get(thscode)
        if known is None:
            grouping['directions'][thscode] = direction
        elif known != direction:
            gaps.append(f'方向冲突 {thscode}: {known} / {direction}（保留前者）')
    role = role.strip() if role else ''
    if role:
        roles = grouping['roles'].setdefault(thscode, [])
        if role not in roles:
            roles.append(role)


def threshold(item, gaps):
    """显式结构化阈值 -> 契约形状；缺字段/类型不对 -> None + 缺口（不解析自由文本）。"""
    raw = item.get('threshold') if isinstance(item, dict) else None
    if raw is None:
        return None
    label = item.get('code') or '?'
    if not isinstance(raw, dict):
        gaps.append(f'阈值不可识别 {label}: threshold 不是对象，交人工核验')
        return None
    metric, op, value, window = raw.get('metric'), raw.get('op'), raw.get('value'), raw.get('window')
    if (metric not in THRESHOLD_METRICS or op not in THRESHOLD_OPS
            or not isinstance(value, (int, float)) or isinstance(value, bool)
            or window != 'close'):
        gaps.append(f'阈值不可识别 {label}: 需要 metric=close_price、op=>=/<=、'
                    f'numeric value、window=close；交人工核验')
        return None
    return {'metric': metric, 'op': op, 'value': value, 'window': window,
            'source': raw.get('source') if isinstance(raw.get('source'), str) else None}


def assemble(data, gaps):
    """watchlist data -> (capped entries, per-purpose declared counts, unique count, grouping)."""
    entries = {}
    counts = {}
    direction_entries = []
    grouping = {'directions': {}, 'roles': {}}
    for purpose in PURPOSES:
        rows = _purpose_entries(data, purpose, gaps)
        counts[purpose] = len(rows)
        for raw, name, direction, role, item in rows:
            normalized = normalize(raw)
            if normalized is None:
                label = direction_label(raw)
                if label:
                    gaps.append(f'方向级条目未纳入竞价（无个股代码，不代表板块宽度）: '
                                f'{label} (用途 {purpose})')
                    direction_entries.append({'purpose': purpose, 'label': label})
                    continue
                gaps.append(f'代码无法归一: {raw!r} (用途 {purpose})')
                continue
            thscode, ticker = normalized
            entry = entries.get(thscode)
            if entry is None:
                entry = entries[thscode] = {'ticker': ticker, 'name': None,
                                            'thscode': thscode, 'source_roles': []}
            item = item if isinstance(item, dict) else {}
            for field in ('direction', 'declared_role', 'condition_text', 'invalidation_text'):
                entry.setdefault(field, None)
            # 后续用途只会补齐它自己声明的字段，绝不把前面的声明覆盖成 None。
            if isinstance(direction, str) and direction.strip():
                entry['direction'] = entry['direction'] or direction
            if isinstance(role, str) and role.strip():
                entry['declared_role'] = entry['declared_role'] or role
            if isinstance(item.get('condition'), str) and not entry['condition_text']:
                entry['condition_text'] = item['condition']
            if isinstance(item.get('invalidation'), str) and not entry['invalidation_text']:
                entry['invalidation_text'] = item['invalidation']
            declared = threshold(item, gaps)
            if declared is not None and entry.get('threshold') is None:
                entry['threshold'] = declared
            entry.setdefault('threshold', None)
            entry['name'] = entry['name'] or name
            if purpose not in entry['source_roles']:
                entry['source_roles'].append(purpose)
            _record_grouping(grouping, thscode, direction, role, gaps)
    ordered = list(entries.values())
    if not ordered:
        gaps.append('观察池无个股样本：无法计算板块宽度')
    if len(ordered) > CAP:
        gaps.append(f'截断 {len(ordered) - CAP} 只（上限 {CAP} 只）：去重后 {len(ordered)} 只，'
                    f"按 {'→'.join(PURPOSES)} 优先序保留前 {CAP} 只")
    kept = {entry['thscode'] for entry in ordered[:CAP]}
    grouping = {kind: {code: value for code, value in mapping.items() if code in kept}
                for kind, mapping in grouping.items()}
    return ordered[:CAP], counts, len(ordered), grouping, direction_entries


def from_watchlist(target_date, base=None, asof=None):
    """Assemble the capped universe for target_date. Degrades with gaps, never fabricates."""
    path, data, gaps = find_watchlist(target_date, base, asof)
    source = {'kind': 'watchlist', 'path': None, 'target_trade_date': None,
              'version_time': None, 'matched': False, 'counts': {}, 'unique': 0, 'kept': 0, 'truncated': 0}
    empty = {'directions': {}, 'roles': {}}
    if path is None:
        return {'universe': [], 'source': source, 'gaps': gaps, 'grouping': empty,
                'direction_entries': []}
    entries, counts, unique, grouping, direction_entries = assemble(data, gaps)
    source.update({'path': str(path), 'matched': True, 'counts': counts, 'unique': unique,
                   'version_time': max(stamp for _, stamp in declared_stamps(data)).isoformat(),
                   'kept': len(entries), 'truncated': unique - len(entries),
                   'target_trade_date': (data or {}).get('target_trade_date')})
    return {'universe': entries, 'source': source, 'gaps': gaps, 'grouping': grouping,
            'direction_entries': direction_entries}
