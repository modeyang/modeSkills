"""Cross-ontology entity lookup over loaded ontology targets."""
from .graph import contains_host_path, walk
from .securities import CompanyEntity, SecurityIndex

LOOKUP_NOTICE = '本输出仅反映静态产业链本体语义映射，不包含实时行情、估值或财务预测，不构成投资建议。'


def _neighbor_summary(node: dict) -> dict:
    return {
        'id': node['id'],
        'name': node['name'],
        'segment': node['segment'],
        'node_kind': node.get('node_kind', 'supply'),
        'stage': node.get('stage'),
        'distance': node['distance'],
    }


def _serialize_entity(entity: CompanyEntity, depth: int) -> dict:
    exposures_by_ontology = []
    for onto, company in entity.records:
        nodes_by_id = {node['id']: node for node in onto.data['config']['nodes']}
        theses = onto.data['config'].get('theses', [])
        theses_by_node: dict[str, list[dict]] = {}
        for thesis in theses:
            for nid in thesis.get('critical_path') or []:
                theses_by_node.setdefault(nid, []).append(thesis)

        exp_entries = []
        onto_theses_map: dict[str, dict] = {}
        for exposure in company.get('exposures') or []:
            node_id = exposure['node']
            node = nodes_by_id.get(node_id, {})
            is_legacy = bool(exposure.get('legacy') or company.get('legacy_only'))
            verification_status = 'unverified' if is_legacy else exposure.get('verification_status', 'unverified')
            linked_theses = theses_by_node.get(node_id, [])
            for thesis in linked_theses:
                onto_theses_map[thesis['id']] = thesis

            upstream = []
            downstream = []
            if depth >= 1 and node_id in nodes_by_id:
                up_nodes, _ = walk(onto.data, node_id, depth, upstream=True)
                down_nodes, _ = walk(onto.data, node_id, depth, upstream=False)
                upstream = sorted((_neighbor_summary(n) for n in up_nodes), key=lambda n: (n['distance'], n['id']))
                downstream = sorted((_neighbor_summary(n) for n in down_nodes), key=lambda n: (n['distance'], n['id']))

            exp_entries.append({
                'business_id': exposure['business_id'],
                'node': node_id,
                'node_name': node.get('name', node_id),
                'node_kind': node.get('node_kind', 'supply'),
                'segment': node.get('segment'),
                'stage': node.get('stage'),
                'role': exposure['role'],
                'facets': list(exposure.get('facets') or []),
                'commercial': exposure.get('commercial'),
                'revenue_disclosed': exposure.get('revenue_disclosed'),
                'as_of': exposure.get('as_of'),
                'verification_status': verification_status,
                'legacy': is_legacy,
                'revenue_exposure_pct': exposure.get('revenue_exposure_pct'),
                'profit_contribution_pct': exposure.get('profit_contribution_pct'),
                'supply_tier': exposure.get('supply_tier'),
                'customer_anchors': list(exposure.get('customer_anchors') or []),
                'global_alignment': exposure.get('global_alignment'),
                'evidence': list(exposure.get('evidence') or []),
                'theses': list(linked_theses),
                'upstream': upstream,
                'downstream': downstream,
            })

        exposures_by_ontology.append({
            'ontology_id': onto.ontology_id,
            'ontology_title': onto.title,
            'adapter': onto.adapter,
            'company_id': company['company_id'],
            'exposures': exp_entries,
            'theses': list(onto_theses_map.values()),
        })

    return {
        'company_id': entity.company_id,
        'name': entity.name,
        'ticker': entity.ticker,
        'market': entity.market,
        'listings': entity.listings,
        'exposures_by_ontology': exposures_by_ontology,
    }


def _serialize_candidate(entity: CompanyEntity) -> dict:
    return {
        'company_id': entity.company_id,
        'name': entity.name,
        'ticker': entity.ticker,
        'market': entity.market,
        'listings': entity.listings,
        'ontologies': [onto.ontology_id for onto, _ in entity.records],
    }


def run_lookup(ontologies, skipped_ontologies, ticker=None, query_text=None, market=None, depth=0) -> dict:
    if depth < 0:
        raise ValueError('depth must be at least 0')
    index = SecurityIndex(ontologies)
    if ticker is not None:
        resolution = index.lookup_ticker(ticker, market_hint=market)
        query_type = 'ticker'
        raw_query = ticker
    elif query_text is not None:
        if market is not None:
            raise ValueError('--market can only be used with --ticker')
        resolution = index.lookup_query(query_text)
        query_type = 'query'
        raw_query = query_text
    else:
        raise ValueError('specify --ticker or --query')

    payload = {
        'schema_version': 1,
        'status': resolution['status'],
        'query_type': query_type,
        'query': raw_query,
        'normalized_key': resolution['normalized_key'],
        'depth': depth,
        'notice': LOOKUP_NOTICE,
        'ontologies': [
            {'id': onto.ontology_id, 'title': onto.title, 'adapter': onto.adapter}
            for onto in ontologies
        ],
        'matches': [_serialize_entity(e, depth) for e in resolution['entities']],
        'candidates': sorted((_serialize_candidate(e) for e in resolution['candidates']), key=lambda c: (c['company_id'], c['name'])),
        'skipped_ontologies': list(skipped_ontologies),
    }
    if contains_host_path(payload):
        raise ValueError('lookup output contains host absolute path')
    return payload
