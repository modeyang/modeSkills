"""Render a single offline graph document."""
import html
import json
import os
from pathlib import Path
from urllib.parse import quote


def _relative_links(data, out, values):
    return [quote(os.path.relpath(data['directory'] / path, out.parent), safe='/')
            for path in values]


def render(data, out, manifest):
    config, edges = data['config'], data['edges']
    companies = []
    for company in data['companies']:
        item = dict(company)
        item['exposures'] = [dict(exposure, evidence=_relative_links(data, out, exposure['evidence']))
                             for exposure in company['exposures']]
        companies.append(item)
    heat_paths = [dict(path, evidence=_relative_links(data, out, path['evidence']))
                  for path in data['heat_paths']]
    payload = json.dumps({
        'title': config['title'], 'subtitle': config['subtitle'],
        'segments': config['segments'], 'facets': config['facets'],
        'nodes': config['nodes'], 'edges': edges, 'companies': companies,
        'heatPaths': heat_paths, 'relationLabels': config.get('relation_labels', {}),
    }, ensure_ascii=False)
    payload = payload.replace('<', r'\u003c').replace('\u2028', r'\u2028').replace('\u2029', r'\u2029')
    escape = html.escape
    segments, nodes = config['segments'], config['nodes']
    width = max(800, len(segments) * 250)
    height = max(260, max(sum(node['segment'] == segment['id'] for node in nodes)
                          for segment in segments) * 110 + 100)
    positions, lanes = {}, []
    for index, segment in enumerate(segments):
        x, lane_width = index * width / len(segments), width / len(segments)
        lanes.append(f'<rect class="lane" x="{x:.1f}" y="0" width="{lane_width:.1f}" height="{height}"/>'
                     f'<text class="lane-label" x="{x + 12:.1f}" y="30">{escape(segment["label"])}</text>')
        for row, node in enumerate(item for item in nodes if item['segment'] == segment['id']):
            positions[node['id']] = (x + lane_width / 2, 85 + row * 110)
    lines = []
    for index, edge in enumerate(edges):
        x1, y1 = positions[edge['from']]
        x2, y2 = positions[edge['to']]
        label = escape(f'{edge["from"]} → {edge["to"]}: {edge["relation"]}')
        lines.append(f'<path class="edge" data-edge="{index}" tabindex="0" role="button" '
                     f'aria-pressed="false" aria-label="{label}" d="M {x1:.1f} {y1:.1f} L {x2:.1f} {y2:.1f}">'
                     f'<title>{label}</title></path>')
    cards = []
    for node in nodes:
        x, y = positions[node['id']]
        ident, name, summary = (escape(node[key], quote=True) for key in ('id', 'name', 'summary'))
        cards.append(f'<g tabindex="0" role="button" data-node="{ident}" aria-pressed="false" '
                     f'aria-label="{name}"><title>{summary}</title><rect class="node" '
                     f'x="{x - 90:.1f}" y="{y - 25:.1f}" width="180" height="50" rx="8"/>'
                     f'<text class="node-label" x="{x:.1f}" y="{y + 5:.1f}" text-anchor="middle">'
                     f'{name}</text></g>')
    gaps = manifest['unmappedNodes'] + manifest['unresolved']
    if manifest.get('unmappedCards'):
        gaps.append('行业未确定的未映射公司卡：' + '、'.join(manifest['unmappedCards']))
    warning = (f'<p id="coverage-warning" role="alert">覆盖警告：{escape("；".join(gaps))}</p>'
               if gaps else '')
    script = (Path(__file__).resolve().parents[1] / 'assets/explorer.js').read_text(encoding='utf-8')
    return f'''<!doctype html>
<html lang="zh-CN"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>{escape(config['title'])}</title><style>
body{{font:16px/1.5 system-ui,sans-serif;color:#172b3a;margin:1.5rem;overflow-wrap:anywhere}}
button,input{{font:inherit}}button{{cursor:pointer;padding:.35rem .65rem}}button:focus-visible,input:focus-visible{{outline:3px solid #b44100;outline-offset:2px}}
button[aria-pressed="true"]{{background:#285268;color:white}}.controls{{display:flex;flex-wrap:wrap;gap:.5rem;align-items:center;margin:.7rem 0}}
.filter-group{{display:flex;flex-wrap:wrap;gap:.35rem;align-items:center}}.graph{{overflow-x:auto;max-width:100%}}
svg{{display:block;min-width:800px;width:100%;height:auto}}.details{{max-width:75ch;overflow-wrap:anywhere}}
.lane{{fill:#f2f6f8;stroke:#c4d1d8}}.lane-label{{font-weight:bold;fill:#172b3a}}.edge{{fill:none;stroke:#577381;stroke-width:2;cursor:pointer}}
.edge:focus{{stroke:#b44100;stroke-width:4;outline:none}}.facet-miss.edge{{stroke:#aebdc4;stroke-dasharray:4 4}}.node{{fill:white;stroke:#285268;stroke-width:2}}.node-label{{fill:#172b3a}}
g[role="button"]{{cursor:pointer}}g:focus .node{{stroke:#b44100;stroke-width:4}}.facet-miss .node{{fill:#f3f6f7;stroke:#9aaeb8;stroke-dasharray:5 4}}.facet-miss .node-label{{fill:#4c5d66}}.facet-hit .node{{stroke:#b44100;stroke-width:4}}.facet-hit.edge{{stroke:#b44100;stroke-width:4}}
#coverage-warning{{padding:1rem;background:#fff0c2;border:2px solid #805500;font-weight:bold}}.exposure,.heat-path{{padding:.65rem 0;border-top:1px solid #c4d1d8}}.source,.mono{{overflow-wrap:anywhere}}.empty{{background:#f2f6f8;padding:.75rem}}
.path-node{{margin:.15rem}}@media(prefers-reduced-motion:reduce){{*,*::before,*::after{{scroll-behavior:auto!important;transition:none!important}}}}
</style></head><body>
<h1>{escape(config['title'])}</h1><p>{escape(config['subtitle'])}</p>
<p>静态结构图；不含市场数据，仅供参考，不构成投资建议。</p>{warning}
<label for="search">搜索节点或公司</label> <input id="search" type="search" placeholder="节点 ID、公司或业务">
<div class="controls"><div class="filter-group"><strong>环节</strong><div id="segment-filters" aria-label="环节筛选"></div></div>
<div class="filter-group"><strong>关系</strong><div id="relation-filters" aria-label="关系筛选"></div></div>
<div class="filter-group"><strong>Facet 强调</strong><div id="facet-filters" aria-label="Facet 强调筛选"></div></div></div>
<div class="controls"><button id="zoom-in" type="button">放大</button><button id="zoom-out" type="button">缩小</button>
<button id="reset" type="button">重置</button></div><p id="empty-state" aria-live="polite" hidden>没有匹配的节点，请调整筛选条件。</p>
<div class="graph" aria-label="产业结构图"><svg id="graph-svg" viewBox="0 0 {width} {height}" role="group" aria-label="环节、节点和关系">{''.join(lanes)}{''.join(lines)}{''.join(cards)}</svg></div>
<section id="details" class="details" aria-live="polite">选择节点查看详情。</section>
<section id="heat-path-panel" hidden><h2>热流路径</h2><p>代表性示意；条件路线不等于普遍配置，也不表示供给或收入传导。</p><div id="heat-paths"></div></section>
<script type="application/json" id="GRAPH_DATA">{payload}</script><script>{script}</script></body></html>'''
