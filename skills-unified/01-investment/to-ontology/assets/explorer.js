(() => {
  let graph;
  try {
    graph = JSON.parse(document.getElementById('GRAPH_DATA')?.textContent || '');
    if (!Array.isArray(graph.nodes) || !Array.isArray(graph.edges)) throw new Error('图谱数据格式无效');
  } catch (error) {
    const panel = document.getElementById('details');
    if (panel) panel.textContent = `无法读取图谱数据：${error.message}`;
    return;
  }
  const $ = id => document.getElementById(id);
  const nodes = new Map(graph.nodes.map(node => [node.id, node]));
  const labels = new Map(graph.nodes.map(node => [node.id, node.name]));
  const cards = [...document.querySelectorAll('[data-node]')];
  const paths = [...document.querySelectorAll('[data-edge]')];
  const allSegments = new Set(graph.segments.map(item => item.id));
  const allRelations = new Set(graph.edges.map(edge => edge.relation));
  const segments = new Set(allSegments), relations = new Set(allRelations);
  let focusedFacet = '', selected = '', selectedEdge = -1, zoom = 1;

  function makeFilters(container, items, selectedValues, onChange, allLabel = '全部', single = false) {
    const isReset = () => single ? selectedValues.size === 0 : selectedValues.size === items.length;
    const button = (value, text, reset = false) => {
      const control = document.createElement('button');
      control.type = 'button';
      control.textContent = text;
      control.dataset.value = value;
      control.setAttribute('aria-pressed', String(reset ? isReset() : selectedValues.has(value)));
      control.addEventListener('click', () => {
        if (reset) {
          if (single) selectedValues.clear();
          else for (const item of items) selectedValues.add(item.id);
        } else if (single) {
          if (selectedValues.has(value)) selectedValues.clear();
          else { selectedValues.clear(); selectedValues.add(value); }
        } else if (selectedValues.has(value)) selectedValues.delete(value);
        else selectedValues.add(value);
        onChange();
      });
      container.append(control);
    };
    button('', allLabel, true);
    items.forEach(item => button(item.id, item.label));
    return () => [...container.children].forEach(control => {
      const isAll = control.dataset.value === '';
      control.setAttribute('aria-pressed', String(isAll
        ? isReset()
        : selectedValues.has(control.dataset.value)));
    });
  }
  const segmentButtons = makeFilters($('segment-filters'), graph.segments, segments, render);
  const relationButtons = makeFilters(
    $('relation-filters'),
    [...allRelations].map(id => ({id, label: graph.relationLabels[id] || id})),
    relations, render,
  );
  const focusedFacets = new Set();
  const facetButtons = makeFilters($('facet-filters'), graph.facets, focusedFacets, () => {
    focusedFacet = [...focusedFacets][0] || '';
    render();
  }, '不强调', true);

  function addText(parent, tag, text, className) {
    const element = document.createElement(tag);
    if (className) element.className = className;
    element.textContent = text == null || text === '' ? '无' : String(text);
    parent.append(element);
    return element;
  }
  function relationLabel(relation) { return graph.relationLabels[relation] || relation; }
  // A missing share must read as unknown; only a verified figure may stand alone.
  function formatPct(value, verified) {
    if (value === null || value === undefined) return '';
    const text = Array.isArray(value) ? `${value[0]}–${value[1]}%` : `${value}%`;
    return verified ? text : `约 ${text}（估算）`;
  }
  function nodeFacetIds(node) {
    return [...new Set([
      ...(node.facets || []),
      ...graph.companies.flatMap(company => company.exposures
        .filter(exposure => exposure.node === node.id).flatMap(exposure => exposure.facets || [])),
    ])];
  }
  function evidenceLinks(parent, evidence) {
    evidence.forEach((path, index) => {
      const link = document.createElement('a');
      link.href = path;
      link.textContent = `证据 ${index + 1}`;
      parent.append(link, document.createTextNode(index + 1 === evidence.length ? '' : ' '));
    });
  }
  function details() {
    const panel = $('details');
    panel.replaceChildren();
    const edge = graph.edges[selectedEdge];
    if (edge) {
      addText(panel, 'h2', `${labels.get(edge.from) || edge.from} → ${labels.get(edge.to) || edge.to}`);
      addText(panel, 'p', `${relationLabel(edge.relation)} · 置信度：${edge.confidence}`);
      addText(panel, 'p', `适用 Facet：${(edge.facets || []).map(id => graph.facets.find(facet => facet.id === id)?.label || id).join('、') || '未限定或证据不足'}`);
      const terms = [
        edge.pricing_power ? `成本传导：${{'cost_pass_through': '可顺价', 'absorbed': '自我消化', 'squeezed': '双向承压'}[edge.pricing_power] || edge.pricing_power}` : '',
        edge.cost_sensitivity !== undefined ? `上游占成本比重：${edge.cost_sensitivity}%` : ''
      ].filter(Boolean);
      if (terms.length) addText(panel, 'p', `${terms.join(' · ')}（本体标注，未附单项证据）`);
      addText(panel, 'p', edge.relation === 'feeds'
        ? '候选产业传导关系；仍需事件、订单和收入证据验证，不能仅凭结构断言受益。'
        : '结构关系；不自动推出公司营收或投资结论。');
      if (edge.pricing_power || edge.cost_sensitivity !== undefined) {
        addText(panel, 'p', '结构关系不证明利润传导：成本可顺价与成本承压都是待验证假设，需要价格、订单和毛利率数据才能成立。');
      }
      if (edge.source_refs?.length) {
        addText(panel, 'h3', '关系来源');
        edge.source_refs.forEach(ref => addText(panel, 'p', ref, 'source'));
      }
      return;
    }
    const node = nodes.get(selected);
    if (!node) { panel.textContent = '选择节点查看详情。'; return; }
    addText(panel, 'h2', node.name);
    addText(panel, 'p', `节点 ID：${node.id}`, 'mono');
    addText(panel, 'p', `定义：${node.summary}`);
    addText(panel, 'p', `卡点：${node.bottleneck || '本体未标注'}`);
    const economics = [
      node.bom_share_pct !== undefined && node.bom_share_pct !== null ? `BOM 成本占比：${node.bom_share_pct}%` : '',
      node.market_size ? `市场规模：${node.market_size.value} ${node.market_size.unit}（${node.market_size.as_of}）` : '',
      node.cr3_cr5 !== undefined && node.cr3_cr5 !== null ? `集中度：CR3 或 CR5 为 ${node.cr3_cr5}%（看本体字段定义）` : '',
      node.capex_intensity ? `资本开支强度：${{'high': '高', 'medium': '中', 'low': '低'}[node.capex_intensity] || node.capex_intensity}` : ''
    ].filter(Boolean);
    addText(panel, 'p', `经济属性（本体标注，未附单项证据）：${economics.join(' · ') || '未标注；这是缺口，不代表没有成本占比或市场规模'}`);
    addText(panel, 'p', `Facet：${nodeFacetIds(node).map(id => graph.facets.find(facet => facet.id === id)?.label || id).join('、') || '未标注（不代表适用所有路线）'}`);
    const upstream = graph.edges.filter(item => item.to === node.id)
      .map(item => `${labels.get(item.from) || item.from}（${relationLabel(item.relation)}）`).join('、');
    const downstream = graph.edges.filter(item => item.from === node.id)
      .map(item => `${labels.get(item.to) || item.to}（${relationLabel(item.relation)}）`).join('、');
    addText(panel, 'p', `上游：${upstream || '无显式关系'}`);
    addText(panel, 'p', `下游：${downstream || '无显式关系'}`);
    const exposures = graph.companies.flatMap(company => company.exposures
      .filter(exposure => exposure.node === node.id).map(exposure => ({company, exposure})));
    addText(panel, 'h3', `公司业务 · ${exposures.length}`);
    if (!exposures.length) {
      addText(panel, 'p', '暂无公司业务映射；这表示覆盖缺口，不代表行业没有参与者。', 'empty');
      return;
    }
    for (const {company, exposure} of exposures) {
      const item = document.createElement('article');
      item.className = 'exposure';
      const role = exposure.role === 'direct' ? '直接业务' : '相邻业务';
      addText(item, 'strong', `${company.name}${company.ticker ? ` (${company.ticker})` : ''}`);
      addText(item, 'p', `${role} · ${exposure.business_id}`);
      addText(item, 'p', `商业化：${exposure.commercial || '未知'} · 营收披露：${exposure.revenue_disclosed || '未知'} · 核验：${exposure.verification_status || '未知'} · 截至：${exposure.as_of || '未知'}`, 'source');
      const verified = exposure.verification_status === 'verified';
      const size = [
        formatPct(exposure.revenue_exposure_pct, verified) ? `收入占比 ${formatPct(exposure.revenue_exposure_pct, verified)}` : '',
        formatPct(exposure.profit_contribution_pct, verified) ? `利润贡献 ${formatPct(exposure.profit_contribution_pct, verified)}` : '',
        exposure.supply_tier ? `供应层级 ${{'tier_1': '一供', 'tier_2': '二供', 'sub_contractor': '代工'}[exposure.supply_tier] || exposure.supply_tier}` : '',
        exposure.customer_anchors?.length ? `绑定客户 ${exposure.customer_anchors.join('、')}` : ''
      ].filter(Boolean);
      addText(item, 'p', `业务规模：${size.join(' · ') || '未量化；这是缺口，不代表占比为零'}`, 'source');
      addText(item, 'p', `Facet：${(exposure.facets || []).map(id => graph.facets.find(facet => facet.id === id)?.label || id).join('、') || '未标注'}`, 'source');
      if (exposure.evidence?.length) evidenceLinks(addText(item, 'p', '证据：'), exposure.evidence);
      panel.append(item);
    }
  }
  function renderHeatPaths() {
    const panel = $('heat-path-panel');
    if (!graph.heatPaths.length) { panel.hidden = true; return; }
    panel.hidden = false;
    const host = $('heat-paths');
    for (const path of graph.heatPaths) {
      const item = document.createElement('article');
      item.className = 'heat-path';
      addText(item, 'h3', path.label);
      addText(item, 'p', [path.route, path.phase].filter(Boolean)
        .map(id => graph.facets.find(facet => facet.id === id)?.label || id).join(' · '), 'source');
      const steps = document.createElement('p');
      path.nodes.forEach((id, index) => {
        if (index) steps.append(document.createTextNode(' → '));
        const button = document.createElement('button');
        button.type = 'button';
        button.className = 'path-node';
        button.textContent = labels.get(id) || id;
        button.title = id;
        button.addEventListener('click', () => {
          $('search').value = '';
          segments.add(nodes.get(id).segment);
          if (graph.edges.length && !graph.edges.some(edge => relations.has(edge.relation) && (edge.from === id || edge.to === id))) {
            allRelations.forEach(relation => relations.add(relation));
          }
          selectNode(id);
        });
        steps.append(button);
      });
      item.append(steps);
      addText(item, 'p', path.conditional || '代表性示意；路线条件以来源为准。', 'source');
      if (path.evidence.length) {
        const refs = document.createElement('p');
        evidenceLinks(refs, path.evidence);
        item.append(refs);
      }
      host.append(item);
    }
  }
  function render() {
    const query = $('search').value.trim().toLocaleLowerCase();
    const relationNodes = new Set(graph.edges.filter(edge => relations.has(edge.relation))
      .flatMap(edge => [edge.from, edge.to]));
    const filteringRelations = relations.size !== allRelations.size;
    const visible = new Set(graph.nodes.filter(node => {
      if (!segments.has(node.segment) || (filteringRelations && !relationNodes.has(node.id))) return false;
      const companyText = graph.companies.filter(company => company.exposures.some(exposure => exposure.node === node.id))
        .flatMap(company => [company.name, company.ticker, ...company.exposures
          .filter(exposure => exposure.node === node.id)
          .flatMap(exposure => [exposure.business_id, ...(exposure.facets || [])])]);
      const haystack = [node.id, node.name, node.summary, ...nodeFacetIds(node), ...companyText]
        .filter(Boolean).join(' ').toLocaleLowerCase();
      return !query || haystack.includes(query);
    }).map(node => node.id));
    cards.forEach(card => {
      const id = card.dataset.node;
      const facetIds = nodeFacetIds(nodes.get(id));
      card.style.display = visible.has(id) ? '' : 'none';
      card.setAttribute('aria-pressed', String(id === selected));
      card.classList.toggle('facet-hit', Boolean(focusedFacet && facetIds.includes(focusedFacet)));
      card.classList.toggle('facet-miss', Boolean(focusedFacet && facetIds.length && !facetIds.includes(focusedFacet)));
    });
    paths.forEach((path, index) => {
      const edge = graph.edges[index];
      const match = relations.has(edge.relation) && visible.has(edge.from) && visible.has(edge.to);
      path.style.display = match ? '' : 'none';
      path.setAttribute('aria-pressed', String(index === selectedEdge));
      path.classList.toggle('facet-hit', Boolean(focusedFacet && edge.facets?.includes(focusedFacet)));
      path.classList.toggle('facet-miss', Boolean(focusedFacet && edge.facets?.length && !edge.facets.includes(focusedFacet)));
    });
    $('empty-state').hidden = visible.size !== 0;
    segmentButtons(); relationButtons(); facetButtons(); details();
    $('graph-svg').style.width = `${zoom * 100}%`;
    $('graph-svg').style.minWidth = `${zoom * 800}px`;
  }
  function updateHash(id) {
    const hash = id ? `#node=${encodeURIComponent(id)}` : '';
    if (location.hash === hash) return;
    if (hash) location.hash = hash;
    else history.pushState(null, '', location.pathname + location.search);
  }
  function selectNode(id) {
    selected = nodes.has(id) ? id : '';
    selectedEdge = -1;
    updateHash(selected);
    render();
  }
  function selectEdge(index) {
    selected = '';
    selectedEdge = index;
    updateHash('');
    render();
  }
  function restore() {
    const id = new URLSearchParams(location.hash.slice(1)).get('node');
    selected = nodes.has(id) ? id : '';
    selectedEdge = -1;
    render();
  }
  cards.forEach(card => {
    card.addEventListener('click', () => selectNode(card.dataset.node));
    card.addEventListener('keydown', event => {
      if (event.key === 'Enter' || event.key === ' ') { event.preventDefault(); selectNode(card.dataset.node); }
    });
  });
  paths.forEach((path, index) => {
    path.addEventListener('click', () => selectEdge(index));
    path.addEventListener('keydown', event => {
      if (event.key === 'Enter' || event.key === ' ') { event.preventDefault(); selectEdge(index); }
    });
  });
  $('search').addEventListener('input', render);
  $('zoom-in').addEventListener('click', () => { zoom = Math.min(2, zoom + 0.25); render(); });
  $('zoom-out').addEventListener('click', () => { zoom = Math.max(0.5, zoom - 0.25); render(); });
  $('reset').addEventListener('click', () => {
    updateHash('');
    $('search').value = '';
    segments.clear(); allSegments.forEach(segment => segments.add(segment));
    relations.clear(); allRelations.forEach(relation => relations.add(relation));
    focusedFacets.clear();
    focusedFacet = '';
    selected = '';
    selectedEdge = -1;
    zoom = 1;
    render();
  });
  window.addEventListener('hashchange', restore);
  window.addEventListener('popstate', restore);
  renderHeatPaths();
  restore();
})();
