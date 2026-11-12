"""Code universe: watchlist four purposes -> deduped, ordered, capped thscode list.

The watchlist for target date D is the closed-loop file written after D-1 close,
so it lives under the *previous* trading day's directory and is found by its
`target_trade_date` field, never by the directory name.
"""
import json
import os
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
# 方向级条目（无个股代码，如 'sector-白酒'）是观察池声明的合法输入，不是坏代码。
SECTOR_PREFIX = 'sector-'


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


def find_watchlist(target_date, base=None):
    """Newest watchlist.json whose target_trade_date == target_date -> (path, data, gaps)."""
    daily = (base or root()) / DAILY
    paths = sorted(daily.glob('*/watchlist.json'), reverse=True) if daily.is_dir() else []
    gaps = []
    if not paths:
        return None, None, [f'watchlist 缺失: {daily}/*/watchlist.json 无文件']
    newest = None
    for path in paths:
        try:
            data = json.loads(path.read_text(encoding='utf-8'))
        except (OSError, ValueError) as exc:
            gaps.append(f'watchlist 不可解析 {path}: {exc}')
            continue
        if not isinstance(data, dict):
            gaps.append(f'watchlist schema 冲突 {path}: 顶层不是对象')
            continue
        if data.get('target_trade_date') == target_date:
            return path, data, gaps
        newest = newest or (path, data.get('target_trade_date'))
    if newest is None:
        gaps.append(f'watchlist 无可用文件: {daily}')
    else:
        gaps.append(f'watchlist 未匹配目标日 {target_date}: 最新 {newest[0]} 的 '
                    f'target_trade_date={newest[1]}')
    return None, None, gaps


def _purpose_entries(data, purpose, gaps):
    """[(raw_code, name, direction, role)] of one purpose. Holdings exposes masked 6-digit ids only."""
    block = data.get(purpose)
    if purpose == 'holdings':
        ids = block.get('deidentified_security_ids') if isinstance(block, dict) else None
        if not isinstance(ids, list):
            gaps.append('持仓腿缺失: watchlist 无 holdings.deidentified_security_ids')
            return []
        return [(value, None, None, None) for value in ids]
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
                     role if isinstance(role, str) else None))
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


def assemble(data, gaps):
    """watchlist data -> (capped entries, per-purpose declared counts, unique count, grouping)."""
    entries = {}
    counts = {}
    grouping = {'directions': {}, 'roles': {}}
    for purpose in PURPOSES:
        rows = _purpose_entries(data, purpose, gaps)
        counts[purpose] = len(rows)
        for raw, name, direction, role in rows:
            normalized = normalize(raw)
            if normalized is None:
                label = direction_label(raw)
                if label:
                    gaps.append(f'方向级条目未纳入竞价（无个股代码，缺板块行情口径）: '
                                f'{label} (用途 {purpose})')
                    continue
                gaps.append(f'代码无法归一: {raw!r} (用途 {purpose})')
                continue
            thscode, ticker = normalized
            entry = entries.get(thscode)
            if entry is None:
                entry = entries[thscode] = {'ticker': ticker, 'name': None,
                                            'thscode': thscode, 'source_roles': []}
            entry['name'] = entry['name'] or name
            entry['source_roles'].append(purpose)
            _record_grouping(grouping, thscode, direction, role, gaps)
    ordered = list(entries.values())
    if len(ordered) > CAP:
        gaps.append(f'截断 {len(ordered) - CAP} 只（上限 {CAP} 只）：去重后 {len(ordered)} 只，'
                    f"按 {'→'.join(PURPOSES)} 优先序保留前 {CAP} 只")
    kept = {entry['thscode'] for entry in ordered[:CAP]}
    grouping = {kind: {code: value for code, value in mapping.items() if code in kept}
                for kind, mapping in grouping.items()}
    return ordered[:CAP], counts, len(ordered), grouping


def from_watchlist(target_date, base=None):
    """Assemble the capped universe for target_date. Degrades with gaps, never fabricates."""
    path, data, gaps = find_watchlist(target_date, base)
    source = {'kind': 'watchlist', 'path': None, 'target_trade_date': None,
              'matched': False, 'counts': {}, 'unique': 0, 'kept': 0, 'truncated': 0}
    empty = {'directions': {}, 'roles': {}}
    if path is None:
        return {'universe': [], 'source': source, 'gaps': gaps, 'grouping': empty}
    entries, counts, unique, grouping = assemble(data, gaps)
    source.update({'path': str(path), 'matched': True, 'counts': counts, 'unique': unique,
                   'kept': len(entries), 'truncated': unique - len(entries),
                   'target_trade_date': (data or {}).get('target_trade_date')})
    return {'universe': entries, 'source': source, 'gaps': gaps, 'grouping': grouping}
