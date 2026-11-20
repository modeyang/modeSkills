"""T4: auction-only derived metrics, sector aggregation, sentiment, recheck anchors.

Every number here is recomputable from the artifact's own `quotes` block: only
auction-stage fields are read, and all bucket edges live in this module.
Thresholds are descriptive, never calibrated or validated; anything that reads like
a judgement is free text for a human to verify.
"""
import datetime as dt
import statistics
from collections import Counter

import datasource

LIMIT_UP_PRICE_PCT = 9.9
VOLUME_RATIO_EDGES = ((2.0, '>=2'), (1.0, '1-2'), (0.5, '0.5-1'))
VOLUME_RATIO_LABELS = ('>=2', '1-2', '0.5-1', '<0.5')
PCT_BUCKETS = ('limit_up_price_open', 'high_open', 'flat_open', 'low_open')
UNCLASSIFIED = 'unclassified'
BENCHMARK_FIELDS = ('thscode', 'ticker', 'name', 'auction_pct', 'tags')
# Prior-day ladder tiers, high to low; `seven_over` is 7+ boards.
LADDER_TIERS = ('seven_over', 'six_board', 'five_board', 'four_board', 'three_board',
                'two_board')
LADDER_FIELDS = ('thscode', 'name', 'board_num', 'seal_nextday')
THRESHOLD_NOTE = ('涨停价开盘按 auction_pct >= 9.9 近似（未区分 ST/科创/创业/北交所涨跌幅限制）；'
                  '开平与量比分档均为描述性阈值，未校准、未回测，仅作人工核验线索')
INDEX_SOURCE = 'hithink-finance index snapshot（index snapshot）'
INDEX_CALIBER = ('指数没有集合竞价撮合价：点位是响应时刻的指数参考值，'
                 '变动为对前收之比，不等于竞价成交价或开盘后涨跌幅')
BENCHMARK_NOTE = '前一日竞价基准，仅作对照；不参与分档阈值，也不作为当日强度结论'
LADDER_NOTE = ('前一日涨停梯队，仅作对照；连板高度取梯队内最高 board_num，延续率为 '
               'seal_nextday 为 true 的占比（首板/连板延续的近似代理），未校准、未回测')


def _number(value):
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def _sum_numbers(values):
    """Sum only real numbers; nulls never become 0."""
    return sum(float(value) for value in values
               if isinstance(value, (int, float)) and not isinstance(value, bool))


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


def indices_context(raw, wanted=None):
    """主要指数参考块：点位/对前收之比，指数没有竞价撮合价。

    `observed_at` 只在供应商显式给出时才有值；`timestamp` 只是响应组装时刻，
    因此这里默认 `null`，绝不用组装时间冒充观测时间。缺点位写缺口，不补 0。
    """
    wanted = wanted or datasource.DEFAULT_INDICES
    if raw is None:
        return {'role': 'context_only', 'source': INDEX_SOURCE, 'assembled_at': None,
                'observed_at': None, 'caliber': INDEX_CALIBER,
                'items': [{'thscode': code, 'name': name, 'level': None,
                           'reference_close': None, 'pct': None} for code, name in wanted],
                'gaps': ['指数缺口: 未取得指数快照，保持 N/A（不补 0）']}
    raw = raw if isinstance(raw, dict) else {}
    by_code = {item.get('thscode'): item for item in raw.get('item') or []
               if isinstance(item, dict)}
    assembled = raw.get('timestamp')
    assembled_at = (dt.datetime.fromtimestamp(assembled / 1000, datasource.SHANGHAI).isoformat()
                    if isinstance(assembled, (int, float)) and not isinstance(assembled, bool)
                    and assembled > 0 else None)
    items = []
    gaps = []
    if assembled_at is None:
        gaps.append('指数缺口: 快照缺少 timestamp，响应组装时间未知（不补 0）')
    for thscode, name in wanted:
        item = by_code.get(thscode)
        level = item.get('level') if item else None
        reference = item.get('reference_close') if item else None
        pct = item.get('pct') if item else None
        if (not isinstance(level, (int, float)) or isinstance(level, bool)
                or not isinstance(reference, (int, float)) or isinstance(reference, bool)
                or reference == 0):
            gaps.append(f'指数缺口: {name}({thscode}) 未取得可用点位或前收，保持 N/A')
            items.append({'thscode': thscode, 'name': name, 'level': None,
                          'reference_close': None, 'pct': None})
            continue
        if not _number(pct):
            pct = round((level - reference) / reference * 100, 4)
            gaps.append(f'指数缺口: {name}({thscode}) 未返回涨跌幅，按点位与前收复算')
        items.append({'thscode': thscode, 'name': name, 'level': level,
                      'reference_close': reference, 'pct': pct})
    return {'role': 'context_only', 'source': INDEX_SOURCE, 'assembled_at': assembled_at,
            'observed_at': raw.get('observed_at') if isinstance(raw.get('observed_at'), str)
            else None,
            'caliber': INDEX_CALIBER, 'items': items, 'gaps': gaps}


def units(quote):
    """只读核验：amount ≈ price × volume × 100 成立才声明元/手，否则 N/A。"""
    price, volume, amount = (quote.get('auction_price'), quote.get('auction_volume'),
                             quote.get('auction_amount'))
    if not all(isinstance(value, (int, float)) and not isinstance(value, bool) and value > 0
               for value in (price, volume, amount)):
        return {'amount_unit': None, 'volume_unit': None}
    if abs(amount - price * volume * 100) <= max(1.0, abs(amount) * 0.02):
        return {'amount_unit': 'yuan', 'volume_unit': 'hand'}
    return {'amount_unit': None, 'volume_unit': None}


def threshold_distance(quote, value):
    """竞价价对冻结收盘阈值的距离；收盘条件永远 pending，不当作已证伪/已确认。"""
    if not isinstance(value, dict) or not _number(value.get('value')):
        return None
    target = value['value']
    price = quote.get('auction_price')
    base = {'metric': value.get('metric'), 'op': value.get('op'), 'value': target,
            'window': value.get('window'), 'price': price if _number(price) else None,
            'status': 'pending_close'}
    if not _number(price):
        return {**base, 'distance_abs': None, 'distance_pct': None, 'side': None}
    delta = round(price - target, 4)
    return {**base, 'distance_abs': delta,
            'distance_pct': round(delta / target * 100, 4) if target else None,
            'side': 'above' if delta > 0 else 'below' if delta < 0 else 'at'}


PURPOSE_LABELS = {'holdings': '持仓', 'core_candidates': '核心候选',
                  'bellwether': '风向标', 'risk': '风险'}
WATCHLIST_NOTE = '单只或少数样本只作为个股样本，不代表行业宽度或板块确认'


def watchlist_groups(universe, quotes):
    """按冻结用途分组；同一证券多用途保留角色，方向级条目单独记缺口。"""
    by_code = {quote.get('thscode'): quote for quote in quotes}
    groups = []
    for purpose in ('holdings', 'core_candidates', 'bellwether', 'risk'):
        rows = [row for row in universe or []
                if purpose in (row.get('source_roles') or [])]
        members = []
        seen = set()
        for row in rows:
            code = row.get('thscode')
            if code in seen:
                continue
            seen.add(code)
            quote = by_code.get(code) or {}
            members.append({
                'thscode': code, 'name': row.get('name'),
                'direction': row.get('direction'),
                'declared_role': row.get('declared_role'),
                'source_roles': list(row.get('source_roles') or []),
                'condition_text': row.get('condition_text'),
                'invalidation_text': row.get('invalidation_text'),
                'auction_price': quote.get('auction_price'),
                'auction_pct': quote.get('auction_pct'),
                'auction_amount': quote.get('auction_amount'),
                'amount_unit': units(quote)['amount_unit'],
                'auction_volume_ratio': quote.get('auction_volume_ratio'),
                'threshold': row.get('threshold'),
                'threshold_distance': threshold_distance(quote, row.get('threshold')),
                'status': 'pending_close' if row.get('threshold') else 'manual',
            })
        groups.append({'purpose': purpose, 'label': PURPOSE_LABELS[purpose],
                       'count': len(members), 'members': members})
    return groups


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


def ladder_baseline(raw, requested_date):
    """Prior-day 连板高度/梯队计数/延续率. Absent or unobserved data is a gap, never zero."""
    days = [day for day in (raw or {}).get('items') or [] if isinstance(day, dict)]
    day = next((entry for entry in days if entry.get('date') == requested_date), None)
    if day is None:
        return None, [f'连板梯队缺口: special limit-up-ladder 未返回 {requested_date}，'
                      f'未编造连板高度']
    boards = day.get('boards')
    if not isinstance(boards, dict):
        boards = {}
    tiers = {}
    entries = []
    for tier in LADDER_TIERS:
        members = [dict({field: item.get(field) for field in LADDER_FIELDS}, tier=tier)
                   for item in boards.get(tier) or [] if isinstance(item, dict)]
        tiers[tier] = len(members)
        entries.extend(members)
    heights = [entry['board_num'] for entry in entries if _number(entry.get('board_num'))]
    # seal_nextday is null for the current date; only observed booleans can be counted.
    observed = [entry['seal_nextday'] for entry in entries
                if isinstance(entry.get('seal_nextday'), bool)]
    sealed = sum(1 for value in observed if value)
    gaps = []
    if not entries:
        gaps.append(f'连板梯队缺口: {requested_date} 梯队为空，连板高度留空')
    if not observed and entries:
        gaps.append(f'连板梯队缺口: {requested_date} 的 seal_nextday 全为 null，延续率留空')
    baseline = {
        'role': 'context_only',
        'date': day.get('date'),
        'max_board_num': max(heights) if heights else None,
        'tier_counts': tiers,
        'entry_count': len(entries),
        'continuation': {'observed': len(observed), 'sealed': sealed,
                         'rate': _ratio(sealed, len(observed))},
        'calibration': 'none',
        'note': LADDER_NOTE,
    }
    return baseline, gaps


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


def sample_breadth(quotes, universe=None, observed_at=None):
    """Observation pool sample breadth: up, down, flat, sample size vs denominator."""
    up = sum(1 for q in quotes if _number(q.get('auction_pct')) and q['auction_pct'] > 0)
    down = sum(1 for q in quotes if _number(q.get('auction_pct')) and q['auction_pct'] < 0)
    flat = sum(1 for q in quotes if _number(q.get('auction_pct')) and q['auction_pct'] == 0)
    total = up + down + flat
    denom = len(universe) if universe else len(quotes)
    coverage = f'{total}/{denom}' if denom else 'N/A'
    return {
        'up': up,
        'down': down,
        'flat': flat,
        'total': total,
        'denominator': denom,
        'coverage': coverage,
        'observed_at': observed_at or '未知',
    }


def derive_forecast(quotes, benchmark=None, optional_evidence=None, sector_groups=None,
                    sentiment=None, universe=None, observed_at=None, anchors=None, **kwargs):
    """Derive provisional market forecast or observation_only report."""
    sb = sample_breadth(quotes, universe=universe, observed_at=observed_at)
    opt = optional_evidence or {}
    raw_breadth = opt.get('breadth') if isinstance(opt, dict) else None

    if (isinstance(raw_breadth, dict)
            and _number(raw_breadth.get('up'))
            and _number(raw_breadth.get('down'))):
        m_up = raw_breadth.get('up')
        m_down = raw_breadth.get('down')
        m_flat = raw_breadth.get('flat') if _number(raw_breadth.get('flat')) else 0
        m_total = raw_breadth.get('total')
        if not _number(m_total):
            m_total = _sum_numbers((m_up, m_down, m_flat))
        m_denom = raw_breadth.get('denominator')
        m_coverage = raw_breadth.get('coverage') or (f'{m_total}/{m_denom}' if m_denom else 'N/A')
        m_obs = raw_breadth.get('observed_at') or '未知'
        mb = {
            'up': m_up,
            'down': m_down,
            'flat': m_flat,
            'total': m_total,
            'denominator': m_denom,
            'coverage': m_coverage,
            'observed_at': m_obs,
        }
    else:
        mb = {
            'up': None,
            'down': None,
            'flat': None,
            'total': None,
            'denominator': None,
            'coverage': 'N/A',
            'observed_at': None,
        }

    # Core evidence check: if full market breadth is missing/insufficient or sample is 0 -> observation_only
    if mb['up'] is None or mb['down'] is None or sb['total'] == 0:
        kind = 'observation_only'
        statement = (f"暂定预判：全市场竞价宽度缺失（N/A），观察池样本（上涨 {sb['up']} / 下跌 {sb['down']}，"
                     f"覆盖 {sb['coverage']}）仅作客观观察，待 09:35 连续竞价验证，不给方向结论。")
        conditions = [
            '09:35 观察全市场开盘成交额与领涨领跌分布',
            '观察池高开与涨停价开盘标的能否守住竞价开盘价',
        ]
        support = [
            '全市场宽度：N/A（来源时点：无，未取得全市场竞价宽度，不补 0，不得将样本宽度当全市场宽度）',
            f"观察池样本宽度：上涨 {sb['up']} 只，下跌 {sb['down']} 只，平盘 {sb['flat']} 只（分母 {sb['denominator']}，覆盖率 {sb['coverage']}，来源时点 {sb['observed_at']}）",
        ]
        counter = [
            '全市场宽度数据 N/A，无法评估全市场广度支持',
            '观察池样本数量有限，不得将样本宽度视为全市场或行业板块宽度',
        ]
        recheck_0935 = [
            '09:35 复核：全市场开盘放量情况与多空力量分布',
            '09:35 复核：观察池重点标的是否出现开盘跳水或未匹配卖单增加',
        ]
    else:
        kind = 'provisional_forecast'
        m_up = mb['up']
        m_down = mb['down']
        m_cov = mb['coverage']
        if m_up > m_down:
            statement = (f"暂定预判：全市场竞价涨多跌少（上涨 {m_up} / 下跌 {m_down}，覆盖 {m_cov}），"
                         f"若 09:35 领涨板块守住开盘价且承接量能放大，早盘开局多头占优；反之若高开回补则转入震荡。")
            conditions = [
                '关键条件1：09:35 观察核心权重与竞价领涨标的是否守住开盘价',
                '关键条件2：开盘 5 分钟成交量能有效放大，承接资金未见明显衰竭',
            ]
            support = [
                f"全市场宽度：上涨 {m_up} 只，下跌 {m_down} 只，平盘 {mb['flat']} 只（分母 {mb['denominator']}，覆盖率 {m_cov}，来源时点 {mb['observed_at']}）",
                f"观察池样本宽度：上涨 {sb['up']} 只，下跌 {sb['down']} 只，平盘 {sb['flat']} 只（分母 {sb['denominator']}，覆盖率 {sb['coverage']}，来源时点 {sb['observed_at']}）",
            ]
            counter = [
                f"全市场仍有下跌 {m_down} 只，防范局部冲高回落与分化风险",
                '若 09:35 领涨标的开盘缺口快速被回补或转绿，则多头占优预判失效',
            ]
            recheck_0935 = [
                '09:35 复核：全市场涨跌家数比是否维持在 1.0 以上',
                '09:35 复核：观察池高开个股承接量能与封单持续性',
            ]
        elif m_down > m_up:
            statement = (f"暂定预判：全市场竞价跌多涨少（上涨 {m_up} / 下跌 {m_down}，覆盖 {m_cov}），"
                         f"若 09:35 跌幅未能收窄且低开承接乏力，早盘空头占优；反之若快速反弹回升则转入震荡。")
            conditions = [
                '关键条件1：09:35 观察低开个股是否有主动买盘入场承接',
                '关键条件2：观察下跌标的是否出现恐慌性抛压扩散',
            ]
            support = [
                f"全市场宽度：下跌 {m_down} 只，上涨 {m_up} 只，平盘 {mb['flat']} 只（分母 {mb['denominator']}，覆盖率 {m_cov}，来源时点 {mb['observed_at']}）",
                f"观察池样本宽度：下跌 {sb['down']} 只，上涨 {sb['up']} 只，平盘 {sb['flat']} 只（分母 {sb['denominator']}，覆盖率 {sb['coverage']}，来源时点 {sb['observed_at']}）",
            ]
            counter = [
                f"全市场仍有上涨 {m_up} 只，局部结构性机会可能逆势活跃",
                '若 09:35 权重股带动指数快速翻红，则空头占优预判失效',
            ]
            recheck_0935 = [
                '09:35 复核：全市场跌幅超 3% 家数是否收窄',
                '09:35 复核：低开标的是否跌破关键支撑位',
            ]
        else:
            statement = (f"暂定预判：全市场竞价涨跌均衡（上涨 {m_up} / 下跌 {m_down}，覆盖 {m_cov}），"
                         f"多空势均力敌，早盘开局方向待连续竞价确认。")
            conditions = [
                '关键条件1：09:35 观察开盘后率先放量拉升的主线板块',
                '关键条件2：观察涨跌家数比在开盘 5 分钟内的倾斜方向',
            ]
            support = [
                f"全市场宽度：上涨 {m_up} 只，下跌 {m_down} 只，平盘 {mb['flat']} 只（分母 {mb['denominator']}，覆盖率 {m_cov}，来源时点 {mb['observed_at']}）",
                f"观察池样本宽度：上涨 {sb['up']} 只，下跌 {sb['down']} 只，平盘 {sb['flat']} 只（分母 {sb['denominator']}，覆盖率 {sb['coverage']}，来源时点 {sb['observed_at']}）",
            ]
            counter = [
                '多空势均力敌，早盘震荡分化概率高',
                '若 09:35 仍无明确主线放量，盘面易陷入无序轮动',
            ]
            recheck_0935 = [
                '09:35 复核：开盘 5 分钟领涨板块是否具有板块效应',
                '09:35 复核：观察池核心标的方向选择',
            ]

    return {
        'kind': kind,
        'statement': statement,
        'conditions': conditions,
        'support': support,
        'counter': counter,
        'recheck_0935': recheck_0935,
        'sample_breadth': sb,
        'market_breadth': mb,
    }

