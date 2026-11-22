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
from .purity import (
    RANKING_POLICY,
    TIER_3_NOTICE,
    TIER_METADATA,
    TIER_ORDER,
    pure_plays_for_node,
)


def _relative_links(data, out, values):
    return [quote(os.path.relpath(data['directory'] / path, out.parent), safe='/')
            for path in values]


def render(data, out, manifest):
    config, edges = data['config'], data['edges']
    companies = []
    for company in data['companies']:
        item = dict(company)
        item['exposures'] = [dict(exposure, evidence=_relative_links(data, out, exposure.get('evidence') or []))
                             for exposure in company['exposures']]
        companies.append(item)
    heat_paths = [dict(path, evidence=_relative_links(data, out, path.get('evidence') or []))
                  for path in data.get('heat_paths', [])]

    def _viewer_purity_entry(entry):
        exposure = entry.get('exposure') or {}
        return {
            'company_id': entry['company_id'],
            'name': entry['name'],
            'ticker': entry.get('ticker'),
            'market': entry.get('market'),
            'listings': list(entry.get('listings') or []),
            'business_id': entry['business_id'],
            'node': entry['node'],
            'role': entry.get('role'),
            'purity_tier': entry['purity_tier'],
            'verification_status': entry.get('verification_status'),
            'revenue_exposure_pct': entry.get('revenue_exposure_pct'),
            'profit_contribution_pct': entry.get('profit_contribution_pct'),
            'supply_tier': entry.get('supply_tier'),
            'commercial': entry.get('commercial'),
            'customer_anchors': list(entry.get('customer_anchors') or []),
            'legacy': bool(entry.get('legacy')),
            'as_of': exposure.get('as_of'),
            'evidence': list(exposure.get('evidence') or []),
            **({'global_alignment': entry['global_alignment']} if entry.get('global_alignment') is not None else {}),
        }

    node_purity_tiers = {}
    for node in config['nodes']:
        direct_only = pure_plays_for_node(companies, node['id'], include_adjacent=False)
        with_adjacent = pure_plays_for_node(companies, node['id'], include_adjacent=True)
        node_purity_tiers[node['id']] = {
            'direct_only': {
                tier: [_viewer_purity_entry(item) for item in direct_only['tiers'][tier]]
                for tier in TIER_ORDER
            },
            'with_adjacent': {
                tier: [_viewer_purity_entry(item) for item in with_adjacent['tiers'][tier]]
                for tier in TIER_ORDER
            },
        }

    payload = json.dumps({
        'title': config['title'], 'subtitle': config['subtitle'],
        'segments': config['segments'], 'facets': config['facets'],
        'nodes': config['nodes'], 'edges': edges, 'companies': companies,
        'heatPaths': heat_paths, 'relationLabels': config.get('relation_labels', {}),
        'relations': RELATION_SEMANTICS, 'confidenceLabels': CONFIDENCE_LABELS,
        'stageLabels': STAGE_LABELS, 'alignmentLabels': GLOBAL_ALIGNMENT_LABELS,
        'nodePurityTiers': node_purity_tiers,
        'purityTierOrder': list(TIER_ORDER),
        'purityTierMetadata': {k: dict(v) for k, v in TIER_METADATA.items()},
        'purityRankingPolicy': dict(RANKING_POLICY),
        'purityTier3Notice': TIER_3_NOTICE,
    }, ensure_ascii=False)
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
            lines_c = []
            for k, item in enumerate(shown):
                exposure, company = item['exposure'], item['company']
                mark = '●' if exposure['role'] == 'direct' else '○'
                lines_c.append(f'<text class="company company-{escape(exposure["role"], quote=True)}" x="{x + 205:.1f}" y="{y - 8 + k * 15:.1f}">{mark} {escape(short_name(company["name"]))}</text>')
            if len(entries) > len(shown):
                lines_c.append(f'<text class="company company-more" x="{x + 205:.1f}" y="{y - 8 + len(shown) * 15:.1f}">+{len(entries) - len(shown)} 家</text>')
            if not entries:
                lines_c.append(f'<text class="company company-none" x="{x + 205:.1f}" y="{y + 4:.1f}">无公司映射</text>')
            tooltip = '；'.join(f'{item["company"]["name"]}（{"直接" if item["exposure"]["role"] == "direct" else "相邻"}）' for item in entries) or '暂无公司业务映射'
            company_groups.append(f'<g class="company-column" data-companies-for="{escape(node["id"], quote=True)}"><title>{escape(node["name"])} 的公司业务：{escape(tooltip)}</title>{"".join(lines_c)}</g>')
    lines = []
    for index, edge in enumerate(edges):
        x1, y1 = positions[edge['from']]
        x2, y2 = positions[edge['to']]
        confidence = edge.get('confidence') or ''
        relation = edge.get('relation') or ''
        semantic = RELATION_SEMANTICS.get(relation, relation)
        conf_label = CONFIDENCE_LABELS.get(confidence, confidence)
        label = escape(f'{edge["from"]} → {edge["to"]}: {relation}')
        title = escape(f'{edge["from"]} → {edge["to"]}：{semantic}（{conf_label}）')
        lines.append(f'<path class="edge confidence-{confidence}" data-edge="{index}" data-confidence="{confidence}" tabindex="0" role="button" aria-pressed="false" aria-label="{label}" d="M {x1:.1f} {y1:.1f} L {x2:.1f} {y2:.1f}"><title>{title}</title></path>')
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
    gaps += [f'edges[{edge["index"]}] {edge["from"]} → {edge["to"]}：替代临界条件未知'
             for edge in manifest.get('missingTippingPoints', [])]
    warning = (f'<p id="coverage-warning" role="alert">覆盖警告：{escape("；".join(gaps))}</p>'
               if gaps else '')
    script = (Path(__file__).resolve().parents[1] / 'assets/explorer.js').read_text(encoding='utf-8')
    return f'''<!doctype html>
<html lang="zh-CN"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>{escape(config['title'])}</title><style>
body{{font:16px system-ui,sans-serif;color:#172b3a;margin:1.5rem;overflow-wrap:anywhere}}
button,input{{font:inherit}}button{{margin:.2rem;cursor:pointer;padding:.35rem .65rem}}button:focus-visible,input:focus-visible{{outline:3px solid #b44100;outline-offset:2px}}
button[aria-pressed="true"]{{background:#285268;color:white}}.controls{{display:flex;flex-wrap:wrap;gap:.5rem;align-items:center;margin:.7rem 0}}
.filter-group{{display:flex;flex-wrap:wrap;gap:.35rem;align-items:center}}.graph{{overflow-x:auto;max-width:100%}}
svg{{display:block;min-width:800px;width:100%;height:auto}}.details{{max-width:100%;overflow-wrap:anywhere}}
.lane{{fill:#f2f6f8;stroke:#c4d1d8}}.lane-label{{font-weight:bold;fill:#172b3a}}
.edge{{fill:none;stroke:#577381;stroke-width:2;cursor:pointer}}.edge:focus{{stroke:#b44100;stroke-width:4;outline:none}}
.edge.confidence-low{{stroke:#a84300;stroke-width:1.5;stroke-dasharray:6 4;opacity:.9}}
.facet-miss.edge{{stroke:#aebdc4;stroke-dasharray:4 4}}
.node{{fill:white;stroke:#285268;stroke-width:2}}.node-label{{fill:#172b3a}}
.company{{font-size:13px;fill:#2f4350}}.company-adjacent{{fill:#6b5a2e}}.company-more{{fill:#577381;font-style:italic}}.company-none{{fill:#8a6d00;font-style:italic}}.company-hidden{{display:none}}
g[role="button"]{{cursor:pointer}}g:focus .node{{stroke:#b44100;stroke-width:4}}
.facet-miss .node{{fill:#f3f6f7;stroke:#9aaeb8;stroke-dasharray:5 4}}.facet-miss .node-label{{fill:#4c5d66}}.facet-hit .node{{stroke:#b44100;stroke-width:4}}.facet-hit.edge{{stroke:#b44100;stroke-width:4}}
#coverage-warning{{padding:1rem;background:#fff0c2;border:2px solid #805500;font-weight:bold}}.exposure,.heat-path{{padding:.65rem 0;border-top:1px solid #c4d1d8}}.source,.mono{{overflow-wrap:anywhere}}.empty{{background:#f2f6f8;padding:.75rem}}
.badge{{padding:.1rem .4rem;border-radius:.3rem;font-weight:bold}}.direct{{background:#c6ecd5}}.adjacent{{background:#f6e2ac}}
.badge.verify{{background:#ffe1cc;border:1px solid #a84300;color:#7a2f00}}.badge.verify.verified{{background:#c6ecd5;border-color:#2d6a4f;color:#14361f}}
.alignment{{color:#40525e;font-style:italic}}.relation{{margin:.15rem 0}}.confidence{{font-weight:bold}}.confidence.low{{color:#a84300}}.legend{{font-size:.9rem;color:#40525e}}
.path-node{{margin:.15rem}}.purity-controls{{display:flex;flex-wrap:wrap;gap:.35rem;align-items:center;margin:.5rem 0}}.purity-tier{{margin:.75rem 0;padding-top:.5rem;border-top:1px solid #c4d1d8}}.purity-tier h4{{margin:.2rem 0 .35rem;font-size:1rem;color:#172b3a}}.purity-notice{{margin:.2rem 0 .45rem;padding:.45rem .65rem;background:#fff6dc;border-left:3px solid #a86400;font-size:.9rem;color:#5c3a00}}.purity-gap{{margin:.35rem 0;padding:.55rem .75rem;background:#f2f6f8;border-left:3px solid #577381;font-size:.92rem}}.purity-empty{{margin:.2rem 0 .5rem;color:#577381;font-size:.9rem;font-style:italic}}.table-wrap{{overflow-x:auto;max-width:100%;margin:.45rem 0 .85rem;border:1px solid #c4d1d8;border-radius:6px;background:#fff}}.purity-table{{border-collapse:collapse;width:100%;min-width:780px;font-size:.9rem;text-align:left}}.purity-table th,.purity-table td{{padding:.45rem .55rem;border-bottom:1px solid #d9e3e8;vertical-align:top;overflow-wrap:normal;word-break:normal}}.purity-table th{{background:#f2f6f8;font-weight:bold;white-space:nowrap;color:#172b3a}}.purity-table tbody tr:last-child td{{border-bottom:none}}.badge.legacy{{background:#e7ecf0;border:1px solid #6b7d8a;color:#2f4350;margin-left:.25rem}}.company-sub{{display:block;font-size:.82rem;color:#577381;margin-top:.15rem}}@media(prefers-reduced-motion:reduce){{*,*::before,*::after{{scroll-behavior:auto!important;transition:none!important}}}}
</style></head><body>
<h1>{escape(config['title'])}</h1><p>{escape(config['subtitle'])}</p>
<p>静态结构图；市场数据缺失。仅供参考，不构成投资建议。</p>{warning}
<p class="legend">连线：实线为高/中置信度，虚线为低置信度；置信度、颜色与校验通过都不代表已核验。节点右侧为公司业务映射：● 直接业务，○ 相邻业务，超出三家用「+N 家」折叠，点击公司列可展开全部公司与证据。「无公司映射」表示当前资料未覆盖，不代表该公司不做这块业务；全部为发行人披露的未核验线索。阶段筛选按节点声明的技术生命周期，未声明归入「阶段未知」并默认可见；替代边上的「替代临界条件」是可观测的替代触发条件（如成本阈值、良率门槛），不是预测。</p>
<label for="search">搜索节点或公司</label> <input id="search" type="search" placeholder="节点 ID、公司或业务">
<div class="controls"><div class="filter-group"><span>环节</span><div id="segment-filters" aria-label="环节筛选"></div></div>
<div class="filter-group"><span>关系</span><div id="relation-filters" aria-label="关系筛选"></div></div>
<div class="filter-group"><span>阶段</span><div id="stage-filters" aria-label="阶段筛选"></div></div>
<div class="filter-group"><span>Facet 强调</span><div id="facet-filters" aria-label="Facet 强调筛选"></div></div></div>
<div class="controls"><button id="zoom-in" type="button">放大</button><button id="zoom-out" type="button">缩小</button>
<button id="reset" type="button">重置</button></div><p id="empty-state" aria-live="polite" hidden>没有匹配的节点，请调整筛选条件。</p>
<div class="graph" aria-label="产业结构图"><svg id="graph-svg" viewBox="0 0 {width} {height}" data-natural-width="{width:.0f}" role="group" aria-label="环节、节点和关系">{''.join(lanes)}{''.join(lines)}{''.join(company_groups)}{''.join(cards)}</svg></div>
<section id="details" class="details" aria-live="polite">选择节点查看详情。</section>
<section id="heat-path-panel" hidden><h2>热流路径</h2><p>代表性示意；条件路线不等于普遍配置，也不表示供给或收入传导。</p><div id="heat-paths"></div></section>
<script type="application/json" id="GRAPH_DATA">{payload}</script><script>{script}</script></body></html>'''
