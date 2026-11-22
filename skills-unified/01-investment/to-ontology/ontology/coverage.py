"""Report coverage gaps using the same inputs and validation as the builder."""

KEYS = ('unmappedNodes', 'externalUnmappedNodes', 'unresolved', 'staleAssignments',
        'missingAssignments', 'invalidEvidence', 'unmigratedCards',
        'unquantifiedExposures', 'missingTippingPoints', 'errors')


def coverage(data, errors):
    result = {key: [] for key in KEYS}
    node_gaps: list[str] = []
    edge_gaps: list[dict] = []
    result['errors'] = errors
    result['unresolved'] = [error for error in errors if 'unknown node' in error]
    result['invalidEvidence'] = [error for error in errors if '.evidence:' in error]
    if not data:
        return {**result, 'missingEvidence': {'nodeCount': 0, 'edgeCount': 0, 'nodes': [], 'edges': []}}
    if data['config'].get('adapter') == 'investrag':
        result['unmappedCards'] = data.get('unmapped_cards', [])
    result['unmigratedCards'] = [company.get('company_id') for company in data['companies']
                                 if company.get('legacy_only')]
    mapped = set()
    for company in data['companies']:
        exposures = company.get('exposures')
        if not isinstance(exposures, list):
            continue
        for exposure in exposures:
            if isinstance(exposure, dict) and exposure.get('role') == 'direct' \
                    and not exposure.get('legacy') \
                    and exposure.get('revenue_exposure_pct') is None:
                result['unquantifiedExposures'].append(
                    {'company': company.get('company_id'), 'business': exposure.get('business_id'),
                     'node': exposure.get('node')})
        for role, field in (('direct', 'chain_nodes'), ('adjacent', 'chain_adjacent')):
            assigned = {e['node'] for e in exposures if isinstance(e, dict)
                        and e.get('role') == role and isinstance(e.get('node'), str)}
            mapped.update(assigned)
            legacy = company.get(field)
            if isinstance(legacy, list) and all(isinstance(n, str) for n in legacy):
                for key, nodes in (('staleAssignments', set(legacy) - assigned),
                                   ('missingAssignments', assigned - set(legacy))):
                    result[key].extend({'company': company.get('company_id'), 'field': field, 'node': n}
                                       for n in sorted(nodes))
    nodes = data['config'].get('nodes')
    if isinstance(nodes, list):
        result['unmappedNodes'] = [
            n['id'] for n in nodes if isinstance(n, dict)
            and isinstance(n.get('id'), str) and n['id'] not in mapped
            and n.get('node_kind', 'supply') == 'supply'
        ]
        result['externalUnmappedNodes'] = [
            n['id'] for n in nodes if isinstance(n, dict)
            and isinstance(n.get('id'), str) and n['id'] not in mapped
            and n.get('node_kind') == 'external'
        ]
        # A node or edge without evidence is a source gap, never a silent pass.
        node_gaps = [n['id'] for n in nodes if isinstance(n, dict)
                     and isinstance(n.get('id'), str) and not n.get('evidence')]
    result['missingTippingPoints'] = [
        {'index': i, 'from': e.get('from'), 'to': e.get('to')}
        for i, e in enumerate(data['edges']) if isinstance(e, dict)
        and e.get('relation') == 'substitute_for' and e.get('tipping_point') is None
    ]
    edge_gaps = [{'from': e.get('from'), 'to': e.get('to'), 'relation': e.get('relation')}
                 for e in data['edges'] if isinstance(e, dict) and not e.get('evidence')]
    return {**result, 'missingEvidence': {'nodeCount': len(node_gaps), 'edgeCount': len(edge_gaps),
                                          'nodes': node_gaps, 'edges': edge_gaps}}
