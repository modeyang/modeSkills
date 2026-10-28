"""Render a single offline graph document."""
import html
import json


def render(data):
    config, edges = data['config'], data['edges']
    payload = json.dumps({'title': config['title'], 'subtitle': config['subtitle'], 'segments': config['segments'], 'facets': config['facets'], 'nodes': config['nodes'], 'edges': edges}, ensure_ascii=False)
    payload = payload.replace('<', r'\u003c').replace('\u2028', r'\u2028').replace('\u2029', r'\u2029')
    escape = html.escape
    segments = config['segments']
    nodes = config['nodes']
    width = max(800, len(segments) * 250)
    height = max(260, max(sum(n['segment'] == s['id'] for n in nodes) for s in segments) * 110 + 100)
    positions = {}
    lanes = []
    for i, segment in enumerate(segments):
        x = i * width / len(segments)
        w = width / len(segments)
        lanes.append(f'<rect class="lane" x="{x:.1f}" y="0" width="{w:.1f}" height="{height}"/><text class="lane-label" x="{x+12:.1f}" y="30">{escape(segment["label"])}</text>')
        for j, node in enumerate(n for n in nodes if n['segment'] == segment['id']):
            positions[node['id']] = (x + w / 2, 85 + j * 110)
    lines = []
    for edge in edges:
        x1, y1 = positions[edge['from']]
        x2, y2 = positions[edge['to']]
        lines.append(f'<path class="edge" d="M {x1:.1f} {y1:.1f} L {x2:.1f} {y2:.1f}"><title>{escape(edge["from"])} → {escape(edge["to"])}: {escape(edge["relation"])}</title></path>')
    cards = []
    for node in nodes:
        x, y = positions[node['id']]
        cards.append(f'<g tabindex="0" role="img" aria-label="{escape(node["name"], quote=True)}"><title>{escape(node["summary"])}</title><rect class="node" x="{x-90:.1f}" y="{y-25:.1f}" width="180" height="50" rx="8"/><text class="node-label" x="{x:.1f}" y="{y+5:.1f}" text-anchor="middle">{escape(node["name"])}</text></g>')
    return f'''<!doctype html>
<html lang="zh-CN"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>{escape(config['title'])}</title>
<style>body{{font:16px system-ui,sans-serif;color:#172b3a;margin:1.5rem}}.graph{{overflow-x:auto}}svg{{display:block;min-width:800px;width:100%;height:auto}}.lane{{fill:#f2f6f8;stroke:#c4d1d8}}.lane-label{{font-weight:bold;fill:#172b3a}}.edge{{fill:none;stroke:#577381;stroke-width:2}}.node{{fill:white;stroke:#285268;stroke-width:2}}.node-label{{fill:#172b3a}}g:focus .node{{stroke:#b44100;stroke-width:4}}</style></head>
<body><h1>{escape(config['title'])}</h1><p>{escape(config['subtitle'])}</p><p>静态结构图；市场数据缺失。仅供参考，不构成投资建议。</p><div class="graph" aria-label="产业结构图"><svg viewBox="0 0 {width} {height}" role="img" aria-label="环节、节点和关系">{''.join(lanes)}{''.join(lines)}{''.join(cards)}</svg></div>
<script type="application/json" id="GRAPH_DATA">{payload}</script></body></html>'''
