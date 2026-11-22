"""Shared Purity Tier bucketing, sorting, and terminal formatting for CLI and HTML views."""
import unicodedata

from .companies import infer_market_from_ticker
from .securities import is_legacy_exposure

TIER_1 = 'tier_1_verified_quantified'
TIER_2 = 'tier_2_unverified_estimated'
TIER_3 = 'tier_3_unquantified_or_disputed'
TIER_ORDER = (TIER_1, TIER_2, TIER_3)

SUPPLY_TIER_RANK = {
    'tier_1': 0,
    'tier_2': 1,
    'sub_contractor': 2,
}

TIER_METADATA = {
    TIER_1: {
        'label': 'Tier 1: 已核验量化',
        'ranked_by_purity': True,
        'description': 'verification_status == verified 且具备 revenue_exposure_pct（非 legacy）。',
    },
    TIER_2: {
        'label': 'Tier 2: 未核验估算',
        'ranked_by_purity': True,
        'description': 'verification_status == unverified 且具备 revenue_exposure_pct（非 legacy）；绝不与 Tier 1 跨桶混排。',
    },
    TIER_3: {
        'label': 'Tier 3: 未量化 / 争议 / 过期 / 遗留',
        'ranked_by_purity': False,
        'description': '缺少 revenue_exposure_pct、verification_status 为 disputed/outdated 或 legacy_only 卡片；未参与纯度排序，仅按 company_id 与 business_id 升序排列。',
    },
}

RANKING_POLICY = {
    'hard_isolation': True,
    'tier_order': list(TIER_ORDER),
    'tier_1_and_2_sort': [
        'revenue_exposure_pct (midpoint desc, interval preserved)',
        'profit_contribution_pct (midpoint desc, unknown last)',
        'supply_tier (tier_1 > tier_2 > sub_contractor > unknown)',
        'company_id asc',
        'business_id asc',
    ],
    'tier_3_sort': 'company_id asc, business_id asc (不参与纯度排序)',
    'tier_3_ranked': False,
}

TIER_3_NOTICE = 'Tier 3（未量化 / 争议 / 过期 / 遗留）未参与纯度排序，仅按 company_id 与 business_id 升序排列。'

TABLE_HEADERS = (
    '公司与代码',
    '市场',
    '角色',
    '核验状态',
    '营收暴露%',
    '利润贡献%',
    '供应层级',
    '商业化阶段',
    '全球对齐',
    '大客户锚点',
)


def _pct_midpoint(value):
    if value is None:
        return None
    if isinstance(value, (list, tuple)) and len(value) == 2:
        return (float(value[0]) + float(value[1])) / 2.0
    return float(value)


def classify_purity_tier(company, exposure):
    is_legacy = is_legacy_exposure(company, exposure)
    status = exposure.get('verification_status')
    revenue = exposure.get('revenue_exposure_pct')
    if is_legacy or revenue is None or status in ('disputed', 'outdated'):
        return TIER_3
    if status == 'verified':
        return TIER_1
    if status == 'unverified':
        return TIER_2
    return TIER_3


def _quantified_sort_key(entry):
    rev = _pct_midpoint(entry['revenue_exposure_pct'])
    profit = _pct_midpoint(entry['profit_contribution_pct'])
    return (
        -(rev if rev is not None else -1.0),
        profit is None,
        -(profit if profit is not None else 0.0),
        SUPPLY_TIER_RANK.get(entry['supply_tier'], 3),
        entry['company_id'],
        entry['business_id'],
    )


def _tier_3_sort_key(entry):
    return (entry['company_id'], entry['business_id'])


def _resolve_market(company):
    market = company.get('market')
    if market:
        return market
    ticker = company.get('ticker')
    if isinstance(ticker, str) and ticker.strip():
        return infer_market_from_ticker(ticker)
    return None


def build_purity_entry(company, exposure, tier):
    return {
        'company_id': company['company_id'],
        'name': company['name'],
        'ticker': company.get('ticker'),
        'market': _resolve_market(company),
        'listings': list(company.get('listings') or []),
        'business_id': exposure['business_id'],
        'node': exposure['node'],
        'role': exposure.get('role'),
        'purity_tier': tier,
        'verification_status': exposure.get('verification_status'),
        'revenue_exposure_pct': exposure.get('revenue_exposure_pct'),
        'profit_contribution_pct': exposure.get('profit_contribution_pct'),
        'supply_tier': exposure.get('supply_tier'),
        'commercial': exposure.get('commercial'),
        'global_alignment': exposure.get('global_alignment'),
        'customer_anchors': list(exposure.get('customer_anchors') or []),
        'legacy': is_legacy_exposure(company, exposure),
        'exposure': exposure,
    }


def pure_plays_for_nodes(companies_list, node_ids, include_adjacent=False):
    allowed_roles = {'direct', 'adjacent'} if include_adjacent else {'direct'}
    buckets = {tier: [] for tier in TIER_ORDER}
    for company in companies_list:
        for exposure in company.get('exposures', []):
            if exposure.get('node') not in node_ids:
                continue
            if exposure.get('role') not in allowed_roles:
                continue
            tier = classify_purity_tier(company, exposure)
            buckets[tier].append(build_purity_entry(company, exposure, tier))
    buckets[TIER_1].sort(key=_quantified_sort_key)
    buckets[TIER_2].sort(key=_quantified_sort_key)
    buckets[TIER_3].sort(key=_tier_3_sort_key)
    return {
        'include_adjacent': bool(include_adjacent),
        'ranking_policy': dict(RANKING_POLICY),
        'tier_metadata': {k: dict(v) for k, v in TIER_METADATA.items()},
        'tier_3_notice': TIER_3_NOTICE,
        'tiers': buckets,
        'companies': buckets[TIER_1] + buckets[TIER_2] + buckets[TIER_3],
    }


def pure_plays_for_node(companies_list, node_id, include_adjacent=False):
    return pure_plays_for_nodes(companies_list, {node_id}, include_adjacent=include_adjacent)


def _fmt_number(value):
    if isinstance(value, bool):
        return str(value)
    if isinstance(value, int):
        return str(value)
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    return f'{value:g}' if isinstance(value, float) else str(value)


def format_pct(value):
    if value is None:
        return '-'
    if isinstance(value, (list, tuple)) and len(value) == 2:
        return f'[{_fmt_number(value[0])}, {_fmt_number(value[1])}]%'
    return f'{_fmt_number(value)}%'


def _display_width(text):
    return sum(2 if unicodedata.east_asian_width(ch) in ('W', 'F') else 1 for ch in text)


def _pad(text, width):
    return text + ' ' * max(0, width - _display_width(text))


def _row_cells(entry):
    company_label = f'{entry["name"]} ({entry["ticker"]})' if entry.get('ticker') else f'{entry["name"]} (-)'
    status = entry.get('verification_status') or '-'
    if entry.get('legacy'):
        status = f'{status} (legacy)'
    anchors = ', '.join(entry.get('customer_anchors') or []) or '-'
    return (
        company_label,
        entry.get('market') or '-',
        entry.get('role') or '-',
        status,
        format_pct(entry.get('revenue_exposure_pct')),
        format_pct(entry.get('profit_contribution_pct')),
        entry.get('supply_tier') or '-',
        entry.get('commercial') or '-',
        entry.get('global_alignment') or '-',
        anchors,
    )


def format_pure_plays_table(result, node_id=None):
    nodes = result.get('nodes') or []
    node_title = node_id or ''
    if nodes and nodes[0].get('id') == node_id:
        node_title = f'{nodes[0]["name"]} ({nodes[0]["id"]})'
    elif nodes:
        node_title = f'{nodes[0]["name"]} ({nodes[0]["id"]})'
    scope = '直接 + 相邻业务 (direct + adjacent)' if result.get('include_adjacent') else '仅直接业务 (direct)'
    lines = [
        f'节点纯正度对比矩阵: {node_title}',
        f'业务范围: {scope}',
        '',
    ]
    tiers = result.get('tiers') or {}
    meta = result.get('tier_metadata') or TIER_METADATA
    for tier_key in TIER_ORDER:
        entries = tiers.get(tier_key) or []
        info = meta.get(tier_key) or TIER_METADATA[tier_key]
        lines.append(f'=== {info["label"]} ({tier_key}) [{len(entries)} 条] ===')
        if not info.get('ranked_by_purity', True):
            lines.append(f'说明: {result.get("tier_3_notice", TIER_3_NOTICE)}')
        if not entries:
            lines.append('（无记录）')
            lines.append('')
            continue
        rows = [_row_cells(entry) for entry in entries]
        widths = [
            max(_display_width(TABLE_HEADERS[i]), *(_display_width(row[i]) for row in rows))
            for i in range(len(TABLE_HEADERS))
        ]
        lines.append('| ' + ' | '.join(_pad(TABLE_HEADERS[i], widths[i]) for i in range(len(TABLE_HEADERS))) + ' |')
        lines.append('| ' + ' | '.join('-' * widths[i] for i in range(len(TABLE_HEADERS))) + ' |')
        for row in rows:
            lines.append('| ' + ' | '.join(_pad(row[i], widths[i]) for i in range(len(TABLE_HEADERS))) + ' |')
        lines.append('')
    if result.get('notice'):
        lines.append(f'提示: {result["notice"]}')
    return '\n'.join(lines)
