"""Report coverage gaps using the same inputs and validation as the builder."""


def coverage(data, errors):
    result = {key: [] for key in ('unmappedNodes', 'unresolved', 'staleAssignments',
                                  'missingAssignments', 'invalidEvidence', 'unmigratedCards',
                                  'unquantifiedExposures', 'errors')}
    result['errors'] = errors
    result['unresolved'] = [error for error in errors if 'unknown node' in error]
    result['invalidEvidence'] = [error for error in errors if '.evidence:' in error]
    if not data:
        return result
    if data['config'].get('adapter') == 'investrag':
        result['unmappedCards'] = data['unmapped_cards']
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
        result['unmappedNodes'] = [n['id'] for n in nodes if isinstance(n, dict)
                                   and isinstance(n.get('id'), str) and n['id'] not in mapped]
    return result
