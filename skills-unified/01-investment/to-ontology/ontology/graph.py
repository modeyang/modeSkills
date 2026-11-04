"""Directed structural queries and portable exports of validated ontology data."""
import json
import sys
import xml.etree.ElementTree as ET
from collections import deque

from .config import STAGE_LABELS

NOTICE = '图遍历是结构可达性推演，不等于公司受损，也不等于价格或利润传导成立，不构成投资建议。'


def walk(data, start, depth, upstream=False):
    nodes = {node['id']: node for node in data['config']['nodes']}
    if start not in nodes:
        raise ValueError(f'unknown node {start}')
    if depth < 1:
        raise ValueError('depth must be at least 1')
    outgoing = {}
    source, target = ('to', 'from') if upstream else ('from', 'to')
    for edge in data['edges']:
        outgoing.setdefault(edge[source], []).append(edge)
    queue = deque([(start, 0)])
    distances = {start: 0}
    relations = []
    while queue:
        current, distance = queue.popleft()
        if distance == depth:
            continue
        for edge in outgoing.get(current, []):
            relations.append(edge)
            neighbor = edge[target]
            if neighbor not in distances:
                distances[neighbor] = distance + 1
                queue.append((neighbor, distance + 1))
    return ([{**nodes[ident], 'distance': distance} for ident, distance in distances.items() if ident != start],
            relations)


def companies(data, node_ids):
    result = []
    for company in data['companies']:
        for exposure in company['exposures']:
            if exposure['node'] in node_ids:
                result.append({'company_id': company['company_id'], 'name': company['name'],
                               'ticker': company['ticker'], 'exposure': exposure})
    # Existing exposure has no numeric purity measure; direct is the only role ranking.
    return sorted(result, key=lambda c: (c['exposure']['role'] != 'direct',
                                         c['company_id'], c['exposure']['business_id']))


def query(data, args):
    if args.depth < 1:
        raise ValueError('depth must be at least 1')
    if (args.upstream or args.downstream or args.pure_plays) and not args.node:
        raise ValueError('--node is required with direction or --pure-plays')
    if not (args.node or args.stage):
        raise ValueError('specify --node or --stage')
    if args.stage and args.stage not in STAGE_LABELS:
        raise ValueError(f'unknown stage {args.stage}')
    all_nodes = data['config']['nodes']
    if args.node and args.node not in {node['id'] for node in all_nodes}:
        raise ValueError(f'unknown node {args.node}')
    if args.upstream or args.downstream:
        nodes, relations = walk(data, args.node, args.depth, args.upstream)
    else:
        nodes = [node for node in all_nodes if not args.node or node['id'] == args.node]
        relations = []
    if args.stage:
        nodes = [node for node in nodes if node.get('stage') == args.stage]
    result = {'notice': NOTICE, 'nodes': nodes, 'relations': relations}
    if args.pure_plays:
        # A node selection always refers to that node, intersected with the stage filter.
        selected = {args.node} if not args.stage or any(n['id'] == args.node and n.get('stage') == args.stage for n in all_nodes) else set()
        result['companies'] = companies(data, selected)
        result['ranking'] = 'direct 优先于 adjacent；同角色按公司及业务 ID 排序，未计算纯度。'
    return result


def shock(data, args):
    nodes, relations = walk(data, args.node, args.depth)
    return {'notice': NOTICE, 'origin': args.node, 'depth': args.depth,
            'nodes': nodes, 'relations': relations,
            'companies': companies(data, {args.node} | {node['id'] for node in nodes})}


def export(data, format):
    nodes = data['config']['nodes']
    edges = data['edges']
    if format == 'networkx':
        return json.dumps({'directed': True, 'multigraph': True, 'graph': {'notice': NOTICE},
                           'nodes': nodes,
                           'links': [{**{k: v for k, v in edge.items() if k not in ('from', 'to')},
                                      'source': edge['from'], 'target': edge['to'], 'key': i}
                                     for i, edge in enumerate(edges)]}, ensure_ascii=False, indent=2)
    if format == 'jsonl':
        print(NOTICE, file=sys.stderr)
        return '\n'.join(json.dumps({'subject': edge['from'], 'predicate': edge['relation'],
                                     'object': edge['to'], 'attributes': edge, 'notice': NOTICE},
                                    ensure_ascii=False) for edge in edges)
    ns = 'http://graphml.graphdrawing.org/xmlns'
    ET.register_namespace('', ns)
    root = ET.Element(f'{{{ns}}}graphml')
    for ident, scope, name in (('notice', 'graph', 'notice'), ('node_data', 'node', 'data_json'),
                               ('edge_data', 'edge', 'data_json'), ('relation', 'edge', 'relation')):
        ET.SubElement(root, f'{{{ns}}}key', {'id': ident, 'for': scope, 'attr.name': name, 'attr.type': 'string'})
    graph = ET.SubElement(root, f'{{{ns}}}graph', {'edgedefault': 'directed'})
    ET.SubElement(graph, f'{{{ns}}}data', {'key': 'notice'}).text = NOTICE
    for node in nodes:
        element = ET.SubElement(graph, f'{{{ns}}}node', {'id': node['id']})
        ET.SubElement(element, f'{{{ns}}}data', {'key': 'node_data'}).text = json.dumps(node, ensure_ascii=False)
    for i, edge in enumerate(edges):
        element = ET.SubElement(graph, f'{{{ns}}}edge', {'id': str(i), 'source': edge['from'], 'target': edge['to']})
        ET.SubElement(element, f'{{{ns}}}data', {'key': 'edge_data'}).text = json.dumps(edge, ensure_ascii=False)
        ET.SubElement(element, f'{{{ns}}}data', {'key': 'relation'}).text = edge['relation']
    return ET.tostring(root, encoding='unicode', xml_declaration=True)
