"""Render a single offline graph document."""
import html
import json
import os
from pathlib import Path
from urllib.parse import quote

from .config import (
    CONFIDENCE_LABELS,
    GLOBAL_ALIGNMENT_LABELS,
    RELATION_SEMANTICS,
    STAGE_LABELS,
)


def render(data, out, manifest):
    config, edges = data['config'], data['edges']
    companies = []
    for company in data['companies']:
        item = dict(company)
        item['exposures'] = [dict(exposure, evidence=[quote(os.path.relpath(data['directory'] / path, out.parent), safe='/') for path in exposure['evidence']]) for exposure in company['exposures']]
        companies.append(item)
    payload = json.dumps({'companies': companies, 'title': config['title'], 'subtitle': config['subtitle'], 'segments': config['segments'], 'facets': config['facets'], 'nodes': config['nodes'], 'edges': edges, 'relations': RELATION_SEMANTICS, 'confidenceLabels': CONFIDENCE_LABELS, 'stageLabels': STAGE_LABELS, 'alignmentLabels': GLOBAL_ALIGNMENT_LABELS}, ensure_ascii=False)
    payload = payload.replace('<', r'\u003c').replace('\u2028', r'\u2028').replace('\u2029', r'\u2029')
    escape = html.escape
    segments = config['segments']
    nodes = config['nodes']
    # Companies sit beside their node so coverage gaps and crowding are visible without clicking.
    companies_by_node = {}
    for company in companies:
        for exposure in company['exposures']:
            companies_by_node.setdefault(exposure['node'], []).append({'company': company, 'exposure': exposure})
    for entries in companies_by_node.values():
        entries.sort(key=lambda item: (item['exposure']['role'] != 'direct', item['company']['name']))

    def short_name(name):
        return name if len(name) <= 8 else name[:7] + '…'

    width = max(1000, len(segments) * 340)
    height = max(260, max(sum(n['segment'] == s['id'] for n in nodes) for s in segments) * 110 + 100)
    positions = {}
    lanes = []
    company_groups = []
    for i, segment in enumerate(segments):
        x = i * width / len(segments)
        w = width / len(segments)
        lanes.append(f'<rect class="lane" x="{x:.1f}" y="0" width="{w:.1f}" height="{height}"/><text class="lane-label" x="{x+12:.1f}" y="27">{escape(segment["label"])}</text>')
        for j, node in enumerate(n for n in nodes if n['segment'] == segment['id']):
            y = 85 + j * 110
            positions[node['id']] = (x + 100, y)
            entries = companies_by_node.get(node['id'], [])
            shown = entries[:3]
            lines = []
            for k, item in enumerate(shown):
                exposure, company = item['exposure'], item['company']
                mark = '●' if exposure['role'] == 'direct' else '○'
                lines.append(f'<text class="company company-{escape(exposure["role"], quote=True)}" x="{x + 205:.1f}" y="{y - 8 + k * 15:.1f}">{mark} {escape(short_name(company["name"]))}</text>')
            if len(entries) > len(shown):
                lines.append(f'<text class="company company-more" x="{x + 205:.1f}" y="{y - 8 + len(shown) * 15:.1f}">+{len(entries) - len(shown)} 家</text>')
            if not entries:
                lines.append(f'<text class="company company-none" x="{x + 205:.1f}" y="{y + 4:.1f}">无公司映射</text>')
            tooltip = '；'.join(f'{i["company"]["name"]}（{"直接" if i["exposure"]["role"] == "direct" else "相邻"}）' for i in entries) or '暂无公司业务映射'
            company_groups.append(f'<g class="company-column" data-companies-for="{escape(node["id"], quote=True)}"><title>{escape(node["name"])} 的公司业务：{escape(tooltip)}</title>{"".join(lines)}</g>')
    lines = []
    for index, edge in enumerate(edges):
        x1, y1 = positions[edge['from']]
        x2, y2 = positions[edge['to']]
        confidence = edge['confidence'] or ''
        relation = edge['relation'] or ''
        semantic = RELATION_SEMANTICS.get(relation, relation)
        lines.append(f'<path class="edge confidence-{confidence}" data-edge="{index}" data-confidence="{confidence}" d="M {x1:.1f} {y1:.1f} L {x2:.1f} {y2:.1f}"><title>{escape(edge["from"])} → {escape(edge["to"])}：{escape(semantic)}（{CONFIDENCE_LABELS[confidence]}）</title></path>')
    cards = []
    for node in nodes:
        x, y = positions[node['id']]
        cards.append(f'<g tabindex="0" role="button" data-node="{escape(node["id"], quote=True)}" aria-pressed="false" aria-label="{escape(node["name"], quote=True)}"><title>{escape(node["summary"])}</title><rect class="node" x="{x-90:.1f}" y="{y-25:.1f}" width="180" height="50" rx="8"/><text class="node-label" x="{x:.1f}" y="{y+5:.1f}" text-anchor="middle">{escape(node["name"])}</text></g>')
    gaps = manifest['unmappedNodes'] + manifest['unresolved']
    gaps += [f'edges[{edge["index"]}] {edge["from"]} → {edge["to"]}：替代临界条件未知'
             for edge in manifest['missingTippingPoints']]
    warning = (f'<p id="coverage-warning" role="alert" style="padding:1rem;background:#fff0c2;border:2px solid #805500;font-weight:bold">覆盖警告：{escape("；".join(gaps))}</p>' if gaps else '')
    script = (Path(__file__).resolve().parents[1] / 'assets/explorer.js').read_text(encoding='utf-8')
    return f'''<!doctype html>
<html lang="zh-CN"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>{escape(config['title'])}</title>
<style>body{{font:16px system-ui,sans-serif;color:#172b3a;margin:1.5rem;overflow-wrap:anywhere}}.graph{{overflow-x:auto;max-width:100%}}svg{{display:block;min-width:800px;width:100%;height:auto}}button,input{{font:inherit}}button{{margin:.2rem;cursor:pointer}}button[aria-pressed="true"]{{background:#285268;color:white}}.controls{{display:flex;flex-wrap:wrap;gap:.5rem;align-items:center}}.details{{max-width:100%;overflow-wrap:anywhere}}.lane{{fill:#f2f6f8;stroke:#c4d1d8}}.lane-label{{font-weight:bold;fill:#172b3a}}.edge{{fill:none;stroke:#577381;stroke-width:2}}.edge.confidence-low{{stroke:#a84300;stroke-width:1.5;stroke-dasharray:6 4;opacity:.9}}.node{{fill:white;stroke:#285268;stroke-width:2}}.node-label{{fill:#172b3a}}.company{{font-size:13px;fill:#2f4350}}.company-adjacent{{fill:#6b5a2e}}.company-more{{fill:#577381;font-style:italic}}.company-none{{fill:#8a6d00;font-style:italic}}.company-hidden{{display:none}}g:focus .node{{stroke:#b44100;stroke-width:4}}.badge{{padding:.1rem .4rem;border-radius:.3rem;font-weight:bold}}.direct{{background:#c6ecd5}}.adjacent{{background:#f6e2ac}}.badge.verify{{background:#ffe1cc;border:1px solid #a84300;color:#7a2f00}}.badge.verify.verified{{background:#c6ecd5;border-color:#2d6a4f;color:#14361f}}.alignment{{color:#40525e;font-style:italic}}.relation{{margin:.15rem 0}}.confidence{{font-weight:bold}}.confidence.low{{color:#a84300}}.legend{{font-size:.9rem;color:#40525e}}</style></head>
<body><h1>{escape(config['title'])}</h1><p>{escape(config['subtitle'])}</p><p>静态结构图；市场数据缺失。仅供参考，不构成投资建议。</p>{warning}<p class="legend">连线：实线为高/中置信度，虚线为低置信度；置信度、颜色与校验通过都不代表已核验。节点右侧为公司业务映射：● 直接业务，○ 相邻业务，超出三家用「+N 家」折叠，点击公司列可展开全部公司与证据。「无公司映射」表示当前资料未覆盖，不代表该公司不做这块业务；全部为发行人披露的未核验线索。阶段筛选按节点声明的技术生命周期，未声明归入「阶段未知」并默认可见；替代边上的「替代临界条件」是可观测的替代触发条件（如成本阈值、良率门槛），不是预测。</p><label for="search">搜索节点</label> <input id="search" type="search" placeholder="节点 ID 或名称"><div class="controls"><span>环节</span><div id="segment-filters" aria-label="环节筛选"></div><span>关系</span><div id="relation-filters" aria-label="关系筛选"></div><span>阶段</span><div id="stage-filters" aria-label="阶段筛选"></div></div><div class="controls"><button id="zoom-in" type="button">放大</button><button id="zoom-out" type="button">缩小</button><button id="reset" type="button">重置</button></div><p id="empty-state" hidden>没有匹配的节点，请调整筛选条件。</p><div class="graph" aria-label="产业结构图"><svg id="graph-svg" viewBox="0 0 {width} {height}" data-natural-width="{width:.0f}" role="group" aria-label="环节、节点和关系">{''.join(lanes)}{''.join(lines)}{''.join(company_groups)}{''.join(cards)}</svg></div>
<section id="details" class="details" aria-live="polite">选择节点查看详情。</section><script type="application/json" id="GRAPH_DATA">{payload}</script><script>{script}</script></body></html>'''
