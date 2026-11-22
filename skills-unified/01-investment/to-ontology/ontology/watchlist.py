"""Standard read-only Watchlist Contract export across loaded ontology targets."""
from .companies import MARKETS, check_no_host_paths
from .graph import contains_host_path
from .purity import TIER_ORDER, classify_purity_tier
from .securities import CompanyEntity, SecurityIndex

WATCHLIST_NOTICE = (
    '本输出仅为静态产业链本体 Watchlist Contract，不包含实时行情、价格信号或买卖建议，不构成投资建议。'
)
EXCLUDED_NODE_KINDS = ('sink', 'bridge')
VALID_ROLES = ('direct', 'adjacent', 'all')
_TIER_RANK = {tier: idx for idx, tier in enumerate(TIER_ORDER)}


def _normalize_filter_values(values, flag_name: str) -> list[str]:
    cleaned: list[str] = []
    seen: set[str] = set()
    for raw in values or ():
        if not isinstance(raw, str) or not raw.strip():
            raise ValueError(f'{flag_name}: expected non-empty value')
        val = raw.strip()
        if val not in seen:
            seen.add(val)
            cleaned.append(val)
    return cleaned


def _normalize_facet_filter(raw: str) -> str:
    val = raw.strip()
    if '=' in val and ':' not in val:
        key, rhs = val.split('=', 1)
        if not key.strip() or not rhs.strip():
            raise ValueError(f'--facet: invalid facet expression {raw!r}')
        return f'{key.strip()}:{rhs.strip()}'
    return val


def _facet_group_key(facet_id: str) -> str:
    return facet_id.split(':', 1)[0] if ':' in facet_id else facet_id


def _effective_facets(node: dict, exposure: dict) -> set[str]:
    """Combine exposure facets with unambiguous (single-valued per dimension) node facets."""
    exp_facets = [f for f in (exposure.get('facets') or ()) if isinstance(f, str) and f]
    node_facets = [f for f in (node.get('facets') or ()) if isinstance(f, str) and f]
    declared_dims = {f.split(':', 1)[0] for f in exp_facets if ':' in f}
    node_dim_counts: dict[str, int] = {}
    for nf in node_facets:
        if ':' in nf:
            dim = nf.split(':', 1)[0]
            node_dim_counts[dim] = node_dim_counts.get(dim, 0) + 1
    effective = set(exp_facets)
    for nf in node_facets:
        if ':' in nf:
            dim = nf.split(':', 1)[0]
            if dim not in declared_dims and node_dim_counts[dim] == 1:
                effective.add(nf)
        else:
            effective.add(nf)
    return effective


def _matches_facets(effective: set[str], facet_groups: dict[str, set[str]]) -> bool:
    if not facet_groups:
        return True
    return all(bool(effective & accepted) for accepted in facet_groups.values())


def _entity_markets(entity: CompanyEntity) -> set[str]:
    markets = {lst['market'] for lst in entity.listings if isinstance(lst.get('market'), str) and lst['market']}
    if isinstance(entity.market, str) and entity.market:
        markets.add(entity.market)
    return markets


def _serialize_item(entity: CompanyEntity, exposures: list[dict]) -> dict:
    sorted_exps = sorted(
        exposures,
        key=lambda e: (e['ontology_id'], e['node'], e['business_id']),
    )
    ontologies = sorted({e['ontology_id'] for e in sorted_exps})
    node_ids = sorted({e['node'] for e in sorted_exps})
    roles = sorted({e['role'] for e in sorted_exps if e.get('role')})
    primary_role = 'direct' if 'direct' in roles else (roles[0] if roles else None)
    global_alignment = sorted({e['global_alignment'] for e in sorted_exps if e.get('global_alignment')})
    customer_anchors = sorted({anchor for e in sorted_exps for anchor in e.get('customer_anchors', [])})
    verification_statuses = sorted({e['verification_status'] for e in sorted_exps if e.get('verification_status')})
    thesis_ids = sorted({tid for e in sorted_exps for tid in e.get('thesis_ids', [])})
    best_tier = min(
        (e['purity_tier'] for e in sorted_exps),
        key=lambda tier: _TIER_RANK.get(tier, len(TIER_ORDER)),
    )
    listings = sorted(
        (dict(lst) for lst in entity.listings),
        key=lambda lst: (not bool(lst.get('primary')), lst.get('market') or '', lst.get('normalized_ticker') or ''),
    )
    return {
        'company_id': entity.company_id,
        'company_ids': list(entity.company_ids),
        'name': entity.name,
        'ticker': entity.ticker,
        'market': entity.market,
        'listings': listings,
        'ontologies': ontologies,
        'node_ids': node_ids,
        'role': primary_role,
        'roles': roles,
        'global_alignment': global_alignment,
        'customer_anchors': customer_anchors,
        'verification_statuses': verification_statuses,
        'purity_tier': best_tier,
        'legacy': any(bool(e.get('legacy')) for e in sorted_exps),
        'thesis_ids': thesis_ids,
        'exposures': sorted_exps,
    }


def _entity_tickers(item: dict) -> list[str]:
    tickers = [
        lst['normalized_ticker']
        for lst in item.get('listings') or ()
        if isinstance(lst.get('normalized_ticker'), str) and lst['normalized_ticker']
    ]
    if not tickers and isinstance(item.get('ticker'), str) and item['ticker'].strip():
        tickers.append(item['ticker'].strip())
    return tickers


def run_watchlist(
    ontologies,
    skipped_ontologies,
    nodes=(),
    segments=(),
    facets=(),
    theses=(),
    markets=(),
    role: str = 'all',
    include_external: bool = False,
) -> dict:
    if role not in VALID_ROLES:
        raise ValueError(f'--role: expected one of {" / ".join(VALID_ROLES)}; got {role!r}')

    node_filters = _normalize_filter_values(nodes, '--node')
    segment_filters = _normalize_filter_values(segments, '--segment')
    raw_facet_filters = _normalize_filter_values(facets, '--facet')
    facet_filters = [_normalize_facet_filter(f) for f in raw_facet_filters]
    thesis_filters = _normalize_filter_values(theses, '--thesis')
    market_filters = _normalize_filter_values(markets, '--market')
    for market in market_filters:
        if market not in MARKETS:
            raise ValueError(f'--market: expected one of {" / ".join(MARKETS)}; got {market!r}')

    node_filter_set = set(node_filters)
    segment_filter_set = set(segment_filters)
    thesis_filter_set = set(thesis_filters)
    market_filter_set = set(market_filters)
    facet_groups: dict[str, set[str]] = {}
    for facet_id in facet_filters:
        facet_groups.setdefault(_facet_group_key(facet_id), set()).add(facet_id)

    allowed_roles = {'direct', 'adjacent'} if role == 'all' else {role}

    # Pre-index per-ontology node metadata and thesis linkage
    onto_meta: dict[str, dict] = {}
    for onto in ontologies:
        nodes_by_id = {node['id']: node for node in onto.data['config'].get('nodes', [])}
        theses_by_node: dict[str, list[dict]] = {}
        theses_by_id: dict[str, dict] = {}
        for thesis in onto.data['config'].get('theses', []) or ():
            theses_by_id[thesis['id']] = thesis
            for nid in thesis.get('critical_path') or ():
                theses_by_node.setdefault(nid, []).append(thesis)
        onto_meta[onto.ontology_id] = {
            'nodes_by_id': nodes_by_id,
            'theses_by_node': theses_by_node,
            'theses_by_id': theses_by_id,
        }

    index = SecurityIndex(ontologies)
    main_items: list[dict] = []
    external_items: list[dict] = []

    for entity in index.entities:
        if market_filter_set and not (_entity_markets(entity) & market_filter_set):
            continue

        supply_exps: list[dict] = []
        external_exps: list[dict] = []

        for onto, company in entity.records:
            meta = onto_meta[onto.ontology_id]
            nodes_by_id = meta['nodes_by_id']
            theses_by_node = meta['theses_by_node']

            for exposure in company.get('exposures') or ():
                node_id = exposure.get('node')
                node = nodes_by_id.get(node_id)
                if node is None:
                    continue
                node_kind = node.get('node_kind', 'supply')
                if node_kind in EXCLUDED_NODE_KINDS:
                    continue
                exp_role = exposure.get('role')
                if exp_role not in allowed_roles:
                    continue
                if node_filter_set and node_id not in node_filter_set:
                    continue
                if segment_filter_set and node.get('segment') not in segment_filter_set:
                    continue
                if facet_groups and not _matches_facets(_effective_facets(node, exposure), facet_groups):
                    continue
                linked_theses = theses_by_node.get(node_id, [])
                linked_thesis_ids = sorted({t['id'] for t in linked_theses})
                if thesis_filter_set and not (set(linked_thesis_ids) & thesis_filter_set):
                    continue

                is_legacy = bool(exposure.get('legacy') or company.get('legacy_only'))
                verification_status = 'unverified' if is_legacy else exposure.get('verification_status', 'unverified')
                purity_tier = classify_purity_tier(company, exposure)

                exp_entry = {
                    'ontology_id': onto.ontology_id,
                    'ontology_title': onto.title,
                    'company_id': company['company_id'],
                    'business_id': exposure['business_id'],
                    'node': node_id,
                    'node_name': node.get('name', node_id),
                    'node_kind': node_kind,
                    'segment': node.get('segment'),
                    'stage': node.get('stage'),
                    'role': exp_role,
                    'facets': list(exposure.get('facets') or []),
                    'verification_status': verification_status,
                    'purity_tier': purity_tier,
                    'legacy': is_legacy,
                    'commercial': exposure.get('commercial'),
                    'revenue_disclosed': exposure.get('revenue_disclosed'),
                    'revenue_exposure_pct': exposure.get('revenue_exposure_pct'),
                    'profit_contribution_pct': exposure.get('profit_contribution_pct'),
                    'supply_tier': exposure.get('supply_tier'),
                    'global_alignment': exposure.get('global_alignment'),
                    'customer_anchors': list(exposure.get('customer_anchors') or []),
                    'as_of': exposure.get('as_of'),
                    'thesis_ids': linked_thesis_ids,
                    'evidence': list(exposure.get('evidence') or []),
                }
                if node_kind == 'external':
                    external_exps.append(exp_entry)
                else:
                    supply_exps.append(exp_entry)

        if external_exps:
            external_items.append(_serialize_item(entity, external_exps))
        selected_main = (supply_exps + external_exps) if include_external else supply_exps
        if selected_main:
            main_items.append(_serialize_item(entity, selected_main))

    main_items.sort(key=lambda item: (item['company_id'], item['name']))
    external_items.sort(key=lambda item: (item['company_id'], item['name']))

    # Build deterministic reverse indices over main_items
    by_node_acc: dict[str, dict] = {}
    by_thesis_acc: dict[str, dict] = {}
    for item in main_items:
        item_tickers = _entity_tickers(item)
        for exp in item['exposures']:
            nid = exp['node']
            node_meta = onto_meta[exp['ontology_id']]['nodes_by_id'][nid]
            node_bucket = by_node_acc.setdefault(
                nid,
                {
                    'node_id': nid,
                    'node_name': exp['node_name'],
                    'node_kind': exp['node_kind'],
                    'ontology_id': exp['ontology_id'],
                    'ontology_ids': set(),
                    'segment': exp['segment'],
                    'stage': exp['stage'],
                    'facets': list(node_meta.get('facets') or []),
                    'company_ids': set(),
                    'tickers': set(),
                    'direct_company_ids': set(),
                    'adjacent_company_ids': set(),
                },
            )
            node_bucket['ontology_ids'].add(exp['ontology_id'])
            node_bucket['company_ids'].add(item['company_id'])
            node_bucket['tickers'].update(item_tickers)
            if exp['role'] == 'direct':
                node_bucket['direct_company_ids'].add(item['company_id'])
            elif exp['role'] == 'adjacent':
                node_bucket['adjacent_company_ids'].add(item['company_id'])

            for tid in exp['thesis_ids']:
                if thesis_filter_set and tid not in thesis_filter_set:
                    continue
                thesis_obj = onto_meta[exp['ontology_id']]['theses_by_id'][tid]
                thesis_bucket = by_thesis_acc.setdefault(
                    tid,
                    {
                        'thesis_id': tid,
                        'statement': thesis_obj['statement'],
                        'ontology_id': exp['ontology_id'],
                        'ontology_ids': set(),
                        'critical_path': list(thesis_obj.get('critical_path') or []),
                        'matched_nodes': set(),
                        'company_ids': set(),
                        'tickers': set(),
                    },
                )
                thesis_bucket['ontology_ids'].add(exp['ontology_id'])
                thesis_bucket['matched_nodes'].add(nid)
                thesis_bucket['company_ids'].add(item['company_id'])
                thesis_bucket['tickers'].update(item_tickers)

    by_node = {}
    for nid in sorted(by_node_acc):
        b = by_node_acc[nid]
        by_node[nid] = {
            'node_id': b['node_id'],
            'node_name': b['node_name'],
            'node_kind': b['node_kind'],
            'ontology_id': b['ontology_id'],
            'ontology_ids': sorted(b['ontology_ids']),
            'segment': b['segment'],
            'stage': b['stage'],
            'facets': sorted(set(b['facets'])),
            'company_ids': sorted(b['company_ids']),
            'tickers': sorted(b['tickers']),
            'direct_company_ids': sorted(b['direct_company_ids']),
            'adjacent_company_ids': sorted(b['adjacent_company_ids']),
        }

    by_thesis = {}
    for tid in sorted(by_thesis_acc):
        b = by_thesis_acc[tid]
        by_thesis[tid] = {
            'thesis_id': b['thesis_id'],
            'statement': b['statement'],
            'ontology_id': b['ontology_id'],
            'ontology_ids': sorted(b['ontology_ids']),
            'critical_path': b['critical_path'],
            'matched_nodes': sorted(b['matched_nodes']),
            'company_ids': sorted(b['company_ids']),
            'tickers': sorted(b['tickers']),
        }

    payload = {
        'schema_version': 1,
        'notice': WATCHLIST_NOTICE,
        'filters': {
            'nodes': node_filters,
            'segments': segment_filters,
            'facets': facet_filters,
            'theses': thesis_filters,
            'markets': market_filters,
            'role': role,
            'include_external': bool(include_external),
            'excluded_node_kinds': list(EXCLUDED_NODE_KINDS),
        },
        'ontologies': [
            {'id': onto.ontology_id, 'title': onto.title, 'adapter': onto.adapter}
            for onto in ontologies
        ],
        'summary': {
            'item_count': len(main_items),
            'external_item_count': len(external_items),
            'node_count': len(by_node),
            'thesis_count': len(by_thesis),
            'ontology_count': len(ontologies),
            'skipped_ontology_count': len(skipped_ontologies),
        },
        'items': main_items,
        'external_items': external_items,
        'by_node': by_node,
        'by_thesis': by_thesis,
        'skipped_ontologies': list(skipped_ontologies),
    }
    path_errors: list[str] = []
    check_no_host_paths(payload, 'watchlist', path_errors)
    if path_errors or contains_host_path(payload):
        raise ValueError('watchlist output contains host absolute path')
    return payload
