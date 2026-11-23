"""Directed structural queries and portable exports of validated ontology data."""
import json
import re
import sys
import xml.etree.ElementTree as ET
from collections import deque

from .companies import check_no_host_paths
from .config import STAGE_LABELS
from .purity import pure_plays_for_nodes

# shortcut: known roots, drive letters, UNC and slash-leading ASCII tokens are detectable; unclassifiable path-like prose can only be approximated, so this is not a guarantee against leaks.
HOST_PATH = re.compile(
    r'(?:/(?:Users|home|root|Volumes|private|tmp|etc|var|opt|mnt|srv|usr|media|run|用户)(?:/|\b)'
    r'|~[/\\]|[A-Za-z]:[/\\]|\\\\[^\s\\]+\\[^\s\\]+'
    # Slash-leading ASCII token: Chinese prose such as 材料/设备/工艺 never starts a segment here.
    r'|(?<![\w.])/(?=[^\s/]*[A-Za-z0-9])[^\s/]+/[^\s/]+)')
URL = re.compile(r'https?://[^\s\"<>]+', re.IGNORECASE)


def contains_host_path(value):
    if isinstance(value, dict):
        return any(contains_host_path(k) or contains_host_path(v) for k, v in value.items())
    if isinstance(value, list):
        return any(contains_host_path(item) for item in value)
    return isinstance(value, str) and bool(HOST_PATH.search(URL.sub('', value)))

NOTICE = '图遍历是结构可达性推演，不等于公司受损，也不等于价格或利润传导成立，不构成投资建议。'


def walk(data, start, depth, upstream=False):
    nodes = {node['id']: node for node in data['config']['nodes']}
    if start not in nodes:
        raise ValueError(f'unknown node {start}')
    if depth < 1:
        raise ValueError('depth must be at least 1')
    outgoing = {}
    for edge in data['edges']:
        if edge['relation'] not in ('feeds', 'processed_into', 'uses'):
            continue
        reverse = (edge['relation'] == 'uses') != upstream
        source, target = (edge['to'], edge['from']) if reverse else (edge['from'], edge['to'])
        outgoing.setdefault(source, []).append((target, edge, reverse))
    queue = deque([start])
    distances = {start: 0}
    relations = []
    while queue:
        current = queue.popleft()
        if distances[current] == depth:
            continue
        for neighbor, edge, reverse in outgoing.get(current, []):
            distance = distances[current] + 1
            if neighbor not in distances:
                distances[neighbor] = distance
                queue.append(neighbor)
            if distances[neighbor] == distance:
                relations.append({**edge, 'traversal_from': current, 'traversal_to': neighbor,
                                  'traversal_direction': 'reverse' if reverse else 'forward'})
    return ([{**nodes[ident], 'distance': distance} for ident, distance in distances.items() if ident != start],
            relations)


def companies(data, node_ids):
    result = []
    for company in data['companies']:
        for exposure in company['exposures']:
            if exposure['node'] in node_ids:
                result.append({'company_id': company['company_id'], 'name': company['name'],
                               'ticker': company.get('ticker'), 'exposure': exposure})
    return sorted(result, key=lambda c: (c['company_id'], c['exposure']['business_id']))


def query(data, args):
    if args.depth < 1:
        raise ValueError('depth must be at least 1')
    include_adjacent = bool(getattr(args, 'include_adjacent', False))
    if include_adjacent and not args.pure_plays:
        raise ValueError('--include-adjacent requires --pure-plays')
    if (args.upstream or args.downstream or args.pure_plays) and not args.node:
        raise ValueError('--node is required with direction or --pure-plays')
    if not (args.node or args.stage or args.theses):
        raise ValueError('specify --node, --stage or --theses')
    if args.stage and args.stage not in STAGE_LABELS:
        raise ValueError(f'unknown stage {args.stage}')
    all_nodes = data['config']['nodes']
    if args.node and args.node not in {node['id'] for node in all_nodes}:
        raise ValueError(f'unknown node {args.node}')
    if args.upstream or args.downstream:
        nodes, relations = walk(data, args.node, args.depth, args.upstream)
    else:
        nodes = [node for node in all_nodes if (args.node or args.stage) and (not args.node or node['id'] == args.node)]
        relations = []
    if args.stage:
        selected = {node['id'] for node in nodes if node.get('stage') == args.stage}
        if args.upstream or args.downstream:
            for edge in reversed(relations):
                if edge['traversal_to'] in selected:
                    selected.add(edge['traversal_from'])
            relations = [edge for edge in relations if edge['traversal_to'] in selected]
        nodes = [node for node in nodes if node['id'] in selected]
    result = {'notice': NOTICE, 'nodes': nodes, 'relations': relations}
    if args.upstream or args.downstream:
        result['origin'] = args.node
    if args.theses:
        result['theses'] = data['config'].get('theses', [])
        result['critical_path_notice'] = 'critical_path 仅为用户声明的节点顺序，未经边连通和因果验证。'
    if args.pure_plays:
        # A node selection always refers to that node, intersected with the stage filter.
        selected = {args.node} if not args.stage or any(n['id'] == args.node and n.get('stage') == args.stage for n in all_nodes) else set()
        tiered = pure_plays_for_nodes(data['companies'], selected, include_adjacent=include_adjacent)
        result.update(tiered)
        result['notice'] = (
            NOTICE
            + ' 纯度分桶按证据确定性硬隔离：Tier 1（已核验量化）与 Tier 2（未核验估算）绝不跨桶混排；'
            + 'Tier 3（未量化/争议/过期/遗留）未参与纯度排序。'
        )
    return result


def shock(data, args):
    nodes, relations = walk(data, args.node, args.depth)
    return {'notice': NOTICE, 'origin': args.node, 'depth': args.depth,
            'nodes': nodes, 'relations': relations,
            'companies': companies(data, {args.node} | {node['id'] for node in nodes})}


def export(data, format):
    nodes = data['config']['nodes']
    edges = data['edges']
    records = data['companies']
    path_errors = []
    check_no_host_paths({'nodes': nodes, 'edges': edges, 'companies': records}, 'export', path_errors)
    if path_errors or contains_host_path({'nodes': nodes, 'edges': edges, 'companies': records}):
        raise ValueError('export contains host absolute paths; remove them before export')
    if format == 'networkx':
        return json.dumps({'directed': True, 'multigraph': True,
                           'graph': {'notice': NOTICE, 'companies': records},
                           'nodes': nodes,
                           'edges': [{**{k: v for k, v in edge.items() if k not in ('from', 'to')},
                                      'source': edge['from'], 'target': edge['to'], 'key': i,
                                      'ontology_edge': edge}
                                     for i, edge in enumerate(edges)]}, ensure_ascii=False, indent=2)
    if format == 'jsonl':
        print(NOTICE, file=sys.stderr)
        lines = ([{'type': 'node', 'data': node} for node in nodes]
                 + [{'type': 'edge', 'subject': edge['from'], 'predicate': edge['relation'],
                     'object': edge['to'], 'attributes': edge} for edge in edges]
                 + [{'type': 'company', 'data': company} for company in records])
        return '\n'.join(json.dumps(line, ensure_ascii=False) for line in lines)
    ns = 'http://graphml.graphdrawing.org/xmlns'
    ET.register_namespace('', ns)
    root = ET.Element(f'{{{ns}}}graphml')
    for ident, scope, name in (('notice', 'graph', 'notice'), ('companies', 'graph', 'companies_json'),
                               ('node_data', 'node', 'data_json'), ('edge_data', 'edge', 'data_json'),
                               ('relation', 'edge', 'relation')):
        ET.SubElement(root, f'{{{ns}}}key', {'id': ident, 'for': scope, 'attr.name': name, 'attr.type': 'string'})
    graph = ET.SubElement(root, f'{{{ns}}}graph', {'edgedefault': 'directed'})
    ET.SubElement(graph, f'{{{ns}}}data', {'key': 'notice'}).text = NOTICE
    ET.SubElement(graph, f'{{{ns}}}data', {'key': 'companies'}).text = json.dumps(records, ensure_ascii=False)
    for node in nodes:
        element = ET.SubElement(graph, f'{{{ns}}}node', {'id': node['id']})
        ET.SubElement(element, f'{{{ns}}}data', {'key': 'node_data'}).text = json.dumps(node, ensure_ascii=False)
    for i, edge in enumerate(edges):
        element = ET.SubElement(graph, f'{{{ns}}}edge', {'id': str(i), 'source': edge['from'], 'target': edge['to']})
        ET.SubElement(element, f'{{{ns}}}data', {'key': 'edge_data'}).text = json.dumps(edge, ensure_ascii=False)
        ET.SubElement(element, f'{{{ns}}}data', {'key': 'relation'}).text = edge['relation']
    return ET.tostring(root, encoding='unicode', xml_declaration=True)
