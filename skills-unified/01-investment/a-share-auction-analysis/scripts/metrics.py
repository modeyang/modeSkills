"""T4: auction-only derived metrics, sector aggregation, sentiment, recheck anchors.

Every number here is recomputable from the artifact's own `quotes` block: only
auction-stage fields are read, and all bucket edges live in this module.
Thresholds are descriptive, never calibrated or validated; anything that reads like
a judgement is free text for a human to verify.
"""
import statistics
from collections import Counter

LIMIT_UP_PRICE_PCT = 9.9
VOLUME_RATIO_EDGES = ((2.0, '>=2'), (1.0, '1-2'), (0.5, '0.5-1'))
VOLUME_RATIO_LABELS = ('>=2', '1-2', '0.5-1', '<0.5')
PCT_BUCKETS = ('limit_up_price_open', 'high_open', 'flat_open', 'low_open')
UNCLASSIFIED = 'unclassified'
BENCHMARK_FIELDS = ('thscode', 'ticker', 'name', 'auction_pct', 'tags')
THRESHOLD_NOTE = ('涨停价开盘按 auction_pct >= 9.9 近似（未区分 ST/科创/创业/北交所涨跌幅限制）；'
                  '开平与量比分档均为描述性阈值，未校准、未回测，仅作人工核验线索')
BENCHMARK_NOTE = '前一日竞价基准，仅作对照；不参与分档阈值，也不作为当日强度结论'


def _number(value):
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def pct_bucket(value):
    if not _number(value):
        return 'missing'
    if value >= LIMIT_UP_PRICE_PCT:
        return 'limit_up_price_open'
    if value > 0:
        return 'high_open'
    if value == 0:
        return 'flat_open'
    return 'low_open'


def volume_ratio_bucket(value):
    if not _number(value):
        return 'missing'
    for edge, label in VOLUME_RATIO_EDGES:
        if value >= edge:
            return label
    return '<0.5'


def _ratio(part, total):
    return round(part / total, 4) if total else None


def derive(quote):
    """Per-quote derived block. Auction fields only; missing numbers stay None."""
    volume = quote.get('auction_volume')
    unmatched = quote.get('auction_unmatched')
    amount = quote.get('auction_amount')
    cap = quote.get('float_market_cap')
    share = (round(unmatched / volume, 4)
             if _number(volume) and volume and _number(unmatched) else None)
    intensity = (round(amount / cap * 100, 6)
                 if _number(amount) and _number(cap) and cap else None)
    return {
        'pct_bucket': pct_bucket(quote.get('auction_pct')),
        'volume_ratio_bucket': volume_ratio_bucket(quote.get('auction_volume_ratio')),
        'unmatched_share': share,
        'turnover_pct': quote.get('auction_turnover_pct'),
        'amount_to_float_cap_pct': intensity,
    }


def sentiment(quotes):
    """Open distribution, limit-up-price opens by name, sample stats, volume-ratio counts."""
    counts = dict.fromkeys(PCT_BUCKETS, 0)
    missing = 0
    pcts = []
    ratios = []
    for quote in quotes:
        bucket = pct_bucket(quote.get('auction_pct'))
        if bucket == 'missing':
            missing += 1
        else:
            counts[bucket] += 1
        if _number(quote.get('auction_pct')):
            pcts.append(quote['auction_pct'])
        if _number(quote.get('auction_volume_ratio')):
            ratios.append(quote['auction_volume_ratio'])

    sample = len(quotes)
    priced = sum(counts.values())
    distribution = {bucket: {'count': counts[bucket], 'ratio': _ratio(counts[bucket], priced)}
                    for bucket in PCT_BUCKETS}
    distribution['limit_up_price_open']['names'] = [
        {'thscode': quote.get('thscode'), 'name': quote.get('name'),
         'auction_pct': quote.get('auction_pct')}
        for quote in sorted((row for row in quotes
                             if pct_bucket(row.get('auction_pct')) == 'limit_up_price_open'),
                            key=lambda row: (-row['auction_pct'], row.get('thscode') or ''))]

    ratio_buckets: dict[str, int] = dict.fromkeys((*VOLUME_RATIO_LABELS, 'missing'), 0)
    for quote in quotes:
        ratio_buckets[volume_ratio_bucket(quote.get('auction_volume_ratio'))] += 1

    return {
        'sample_size': sample,
        'priced_sample_size': priced,
        'missing_pct_count': missing,
        'open_distribution': distribution,
        'mean_pct': round(statistics.fmean(pcts), 4) if pcts else None,
        'median_pct': round(statistics.median(pcts), 4) if pcts else None,
        'volume_ratio_buckets': ratio_buckets,
        'thresholds': {
            'limit_up_price_open_pct': LIMIT_UP_PRICE_PCT,
            'volume_ratio_edges': [edge for edge, _ in reversed(VOLUME_RATIO_EDGES)],
            'calibration': 'none',
            'note': THRESHOLD_NOTE,
        },
    }


def sector_groups(quotes, grouping=None):
    """Group the dated sample by watchlist direction. Unknown/blank -> unclassified, never guessed."""
    directions = (grouping or {}).get('directions') or {}
    roles = (grouping or {}).get('roles') or {}
    buckets = {}
    for quote in quotes:
        thscode = quote.get('thscode')
        direction = directions.get(thscode)
        label = direction.strip() if isinstance(direction, str) and direction.strip() else UNCLASSIFIED
        bucket = buckets.setdefault(label, {'quotes': [], 'roles': []})
        bucket['quotes'].append(quote)
        for role in roles.get(thscode) or []:
            if role not in bucket['roles']:
                bucket['roles'].append(role)

    groups = []
    for label, bucket in buckets.items():
        pcts = [quote['auction_pct'] for quote in bucket['quotes']
                if _number(quote.get('auction_pct'))]
        groups.append({
            'label': label,
            'count': len(bucket['quotes']),
            'mean_pct': round(statistics.fmean(pcts), 4) if pcts else None,
            'limit_up_price_open': sum(1 for value in pcts if value >= LIMIT_UP_PRICE_PCT),
            'roles': bucket['roles'],
            'members': [{'thscode': quote.get('thscode'), 'name': quote.get('name'),
                         'auction_pct': quote.get('auction_pct')}
                        for quote in bucket['quotes']],
        })
    groups.sort(key=lambda group: (-group['count'],
                                   -(group['mean_pct'] if group['mean_pct'] is not None
                                     else float('-inf')),
                                   group['label']))

    gaps = []
    if UNCLASSIFIED in buckets:
        gaps.append(f'{len(buckets[UNCLASSIFIED]["quotes"])} 只无 watchlist direction，'
                    f'归入 {UNCLASSIFIED}（不按名称或行情猜测板块/题材）')
    return groups, gaps


def benchmark_context(raw, requested_date):
    """Prior-day auction benchmark: context only, sanitized, with its own date."""
    raw = raw or {}
    items = [{field: item[field] for field in BENCHMARK_FIELDS if field in item}
             for item in raw.get('item') or [] if isinstance(item, dict)]
    tags = Counter(tag for item in items for tag in item.get('tags') or []
                   if isinstance(tag, str))
    context = {
        'role': 'context_only',
        'requested_date': requested_date,
        'date': raw.get('date'),
        'date_ms': raw.get('date_ms'),
        'item_count': len(items),
        'tags': [{'tag': tag, 'count': count}
                 for tag, count in sorted(tags.items(), key=lambda pair: (-pair[1], pair[0]))],
        'items': items,
        'note': BENCHMARK_NOTE,
    }
    gaps = []
    if context['date'] != requested_date:
        gaps.append(f'竞价基准日期不一致: 请求 {requested_date}，返回 {context["date"]}（仅作对照）')
    return context, gaps


def _fmt(value):
    return 'N/A' if value is None else f'{value:g}'


def _anchor(kind, quote, action):
    label = f"{quote.get('name') or quote.get('thscode')}({quote.get('ticker') or quote.get('thscode')})"
    return {
        'kind': kind,
        'thscode': quote.get('thscode'),
        'name': quote.get('name'),
        'auction_pct': quote.get('auction_pct'),
        'text': f"{label} 竞价 {_fmt(quote.get('auction_pct'))}%，"
                f"量比 {_fmt(quote.get('auction_volume_ratio'))}；09:35 复核{action}",
    }


def recheck_anchors(quotes, risk_codes=None):
    """Short deterministic 09:35 checklist: template strings, no prose judgement."""
    risk_codes = risk_codes or set()
    priced = [quote for quote in quotes if _number(quote.get('auction_pct'))]

    def order(quote):
        ratio = quote.get('auction_volume_ratio')
        return (-quote['auction_pct'], -(ratio if _number(ratio) else 0.0),
                quote.get('thscode') or '')

    anchors = [
        _anchor('limit_up_price_open', quote, '开盘价是否守住、竞价量是否延续')
        for quote in sorted((row for row in priced
                             if row['auction_pct'] >= LIMIT_UP_PRICE_PCT), key=order)[:3]]
    anchors += [
        _anchor('widest_gap_up', quote, '高开是否被回补')
        for quote in sorted((row for row in priced
                             if 0 < row['auction_pct'] < LIMIT_UP_PRICE_PCT), key=order)[:2]]
    anchors += [
        _anchor('risk_gap_down', quote, '是否继续走弱/背离')
        for quote in sorted((row for row in priced
                             if row['auction_pct'] < 0 and row.get('thscode') in risk_codes),
                            key=order)[:2]]
    return anchors
