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
  const cards = [...document.querySelectorAll('[data-node]')];
  const companyColumns = [...document.querySelectorAll('[data-companies-for]')];
  const paths = [...document.querySelectorAll('[data-edge]')];

  // Searching a company name should surface the nodes it maps to.
  const nodeCompanyNames = new Map();
  graph.companies.forEach(company => (company.exposures || []).forEach(exposure => {
    const names = nodeCompanyNames.get(exposure.node) || [];
    names.push(company.name.toLocaleLowerCase(), (company.ticker || '').toLocaleLowerCase());
    nodeCompanyNames.set(exposure.node, names);
  }));

  let segment = '', relation = '', stage = '', focusedFacet = '', selected = '', selectedEdge = -1, zoom = 1;
  const label = id => nodes.get(id)?.name || id;

  // Confidence is a claim about the relation, never a verification result.
  const confidenceLabels = {high: '高置信度', medium: '中置信度', low: '低置信度'};
  const verificationLabels = {verified: '已核验', unverified: '未核验', disputed: '有争议', outdated: '已过期'};
  const confidenceLabel = value => graph.confidenceLabels?.[value] || confidenceLabels[value] || value;
  const relationText = value => graph.relations?.[value] || graph.relationLabels?.[value] || value;

  function addRelations(panel, heading, edges) {
    if (!edges.length) return;
    const title = document.createElement('h3');
    title.textContent = heading;
    panel.append(title);
    edges.forEach(edge => {
      const p = document.createElement('p');
      p.className = 'relation';
      const confidence = document.createElement('span');
      confidence.className = `confidence ${edge.confidence}`;
      confidence.textContent = confidenceLabel(edge.confidence);
      p.append(`${label(edge.from)} → ${label(edge.to)}：${relationText(edge.relation)} · `, confidence);
      // A substitute edge carries an observable trigger, not a forecast.
      if (edge.relation === 'substitute_for' && edge.tipping_point) {
        const tipping = document.createElement('span');
        tipping.className = 'alignment';
        tipping.textContent = ` · 替代临界条件：${edge.tipping_point}`;
        p.append(tipping);
      }
      panel.append(p);
    });
  }

  function filters(container, items, get, set) {
    if (!container) return () => {};
    const add = (value, text) => {
      const button = document.createElement('button');
      button.type = 'button';
      button.textContent = text;
      button.dataset.value = value;
      button.addEventListener('click', () => { set(value); render(); });
      container.append(button);
    };
    add('', '全部');
    items.forEach(item => add(item.id, item.label));
    return () => [...container.children].forEach(button => button.setAttribute('aria-pressed', String(button.dataset.value === get())));
  }

  const segmentButtons = filters($('segment-filters'), graph.segments, () => segment, value => segment = value);
  const relationButtons = filters(
    $('relation-filters'),
    [...new Set(graph.edges.map(edge => edge.relation))].map(id => ({id, label: relationText(id)})),
    () => relation,
    value => relation = value,
  );
  // Undeclared stages are a real category: they appear as 未知 and stay visible by default.
  const stageItems = [...new Set(graph.nodes.map(node => node.stage).filter(Boolean))]
    .map(id => ({id, label: graph.stageLabels?.[id] || id}));
  if (graph.nodes.some(node => !node.stage)) stageItems.push({id: 'unknown', label: '阶段未知'});
  const stageButtons = filters($('stage-filters'), stageItems, () => stage, value => stage = value);
  const facetButtons = filters($('facet-filters'), graph.facets || [], () => focusedFacet, value => focusedFacet = value);

  function addText(parent, tag, text, className) {
    const element = document.createElement(tag);
    if (className) element.className = className;
    element.textContent = text == null || text === '' ? '无' : String(text);
    parent.append(element);
    return element;
  }

  function formatPct(value, verified) {
    if (value === null || value === undefined) return '';
    const text = Array.isArray(value) ? `${value[0]}–${value[1]}%` : `${value}%`;
    return verified ? text : `约 ${text}（估算）`;
  }

  function nodeFacetIds(node) {
    if (!node) return [];
    return [...new Set([
      ...(node.facets || []),
      ...graph.companies.flatMap(company => (company.exposures || [])
        .filter(exposure => exposure.node === node.id).flatMap(exposure => exposure.facets || [])),
    ])];
  }

  function evidenceLinks(parent, evidence) {
    (evidence || []).forEach((path, index) => {
      const link = document.createElement('a');
      link.href = path;
      link.textContent = `证据 ${index + 1}`;
      parent.append(link, document.createTextNode(index + 1 === evidence.length ? '' : ' '));
    });
  }

  function details() {
    const panel = $('details');
    panel.replaceChildren();
    const add = (name, value) => {
      const p = document.createElement('p');
      const strong = document.createElement('strong');
      strong.textContent = name + '：';
      p.append(strong, document.createTextNode(value || '无'));
      panel.append(p);
      return p;
    };

    const edge = graph.edges[selectedEdge];
    if (edge) {
      const title = document.createElement('h2');
      title.textContent = `${label(edge.from)} → ${label(edge.to)}`;
      panel.append(title);
      add('关系', `${relationText(edge.relation)} · 置信度：${confidenceLabel(edge.confidence)}`);
      if (edge.relation === 'substitute_for' && edge.tipping_point) {
        add('替代临界条件', edge.tipping_point);
      }
      add('适用 Facet', (edge.facets || []).map(id => graph.facets?.find(f => f.id === id)?.label || id).join('、') || '未限定或证据不足');
      const terms = [
        edge.pricing_power ? `成本传导：${{'cost_pass_through': '可顺价', 'absorbed': '自我消化', 'squeezed': '双向承压'}[edge.pricing_power] || edge.pricing_power}` : '',
        edge.cost_sensitivity !== undefined ? `成本比重：${edge.cost_sensitivity}%` : ''
      ].filter(Boolean);
      if (terms.length) add('经济属性', `${terms.join(' · ')}（本体标注，未附单项证据）`);
      add('性质', edge.relation === 'feeds'
        ? '候选产业传导关系；仍需事件、订单和收入证据验证，不能仅凭结构断言受益。'
        : '结构关系；不自动推出公司营收或投资结论。');
      if (edge.pricing_power || edge.cost_sensitivity !== undefined) {
        add('提示', '结构关系不证明利润传导：成本可顺价与成本承压都是待验证假设，需要价格、订单和毛利率数据才能成立。');
      }
      if (edge.evidence?.length) {
        const p = document.createElement('p');
        p.append(document.createTextNode('证据：'));
        evidenceLinks(p, edge.evidence);
        panel.append(p);
      }
      return;
    }

    const node = nodes.get(selected);
    if (!node) { panel.textContent = '选择节点查看详情。'; return; }
    const title = document.createElement('h2');
    title.textContent = node.name;
    panel.append(title);
    add('节点 ID', node.id);
    add('定义', node.summary);
    const incoming = graph.edges.filter(edge => edge.to === node.id);
    const outgoing = graph.edges.filter(edge => edge.from === node.id);
    if (!incoming.length && !outgoing.length) add('关系', '暂无已登记关系');
    addRelations(panel, '指向此节点的关系', incoming);
    addRelations(panel, '从此节点出发的关系', outgoing);
    add('卡点', node.bottleneck);
    add('Facet', (node.facets || []).map(id => graph.facets?.find(f => f.id === id)?.label || id).join('、'));
    add('生命周期阶段', node.stage ? (graph.stageLabels?.[node.stage] || node.stage) : '未知（未填写）');
    add('全球锚点', node.global_benchmark || '未知（未填写）');
    const economics = [
      node.bom_share_pct !== undefined && node.bom_share_pct !== null ? `BOM 成本占比：${node.bom_share_pct}%` : '',
      node.market_size ? `市场规模：${node.market_size.value} ${node.market_size.unit}（${node.market_size.as_of}）` : '',
      node.cr3_cr5 !== undefined && node.cr3_cr5 !== null ? `集中度：CR3 或 CR5 为 ${node.cr3_cr5}%（看本体字段定义）` : '',
      node.capex_intensity ? `资本开支强度：${{'high': '高', 'medium': '中', 'low': '低'}[node.capex_intensity] || node.capex_intensity}` : ''
    ].filter(Boolean);
    if (economics.length) {
      add('经济属性（本体标注，未附单项证据）', economics.join(' · '));
    }
    const exposures = graph.companies.flatMap(company => (company.exposures || []).filter(exposure => exposure.node === node.id).map(exposure => ({company, exposure})));
    if (!exposures.length) { add('公司覆盖缺口', '暂无公司业务映射'); return; }
    const heading = document.createElement('h3');
    heading.textContent = '公司业务';
    panel.append(heading);
    exposures.forEach(({company, exposure}) => {
      const p = document.createElement('p');
      const badge = document.createElement('span');
      badge.className = `badge ${exposure.role}`;
      badge.textContent = exposure.role === 'direct' ? '直接业务' : '相邻业务';
      const status = document.createElement('span');
      status.className = `badge verify ${exposure.verification_status}`;
      status.textContent = verificationLabels[exposure.verification_status] || exposure.verification_status;
      status.title = exposure.verification_status;
      p.append(badge, status, document.createTextNode(` ${company.name} (${company.ticker}) · ${exposure.business_id} · ${exposure.as_of || '未知'} `));
      if (exposure.global_alignment) {
        const alignment = document.createElement('span');
        alignment.className = 'badge alignment';
        alignment.textContent = `全球对齐：${graph.alignmentLabels?.[exposure.global_alignment] || exposure.global_alignment} `;
        p.append(alignment);
      }
      const verified = exposure.verification_status === 'verified';
      const size = [
        formatPct(exposure.revenue_exposure_pct, verified) ? `收入占比 ${formatPct(exposure.revenue_exposure_pct, verified)}` : '',
        formatPct(exposure.profit_contribution_pct, verified) ? `利润贡献 ${formatPct(exposure.profit_contribution_pct, verified)}` : '',
        exposure.supply_tier ? `供应层级 ${{'tier_1': '一供', 'tier_2': '二供', 'sub_contractor': '代工'}[exposure.supply_tier] || exposure.supply_tier}` : '',
        exposure.customer_anchors?.length ? `绑定客户 ${exposure.customer_anchors.join('、')}` : ''
      ].filter(Boolean);
      if (size.length) {
        const sizeSpan = document.createElement('span');
        sizeSpan.className = 'alignment';
        sizeSpan.textContent = `业务规模：${size.join(' · ')} `;
        p.append(sizeSpan);
      }
      (exposure.evidence || []).forEach((path, i) => {
        const link = document.createElement('a');
        link.href = path;
        link.textContent = `证据 ${i + 1}`;
        p.append(link, ' ');
      });
      panel.append(p);
    });
  }

  function renderHeatPaths() {
    const panel = $('heat-path-panel');
    if (!panel || !graph.heatPaths?.length) { if (panel) panel.hidden = true; return; }
    panel.hidden = false;
    const host = $('heat-paths');
    host.replaceChildren();
    for (const path of graph.heatPaths) {
      const item = document.createElement('article');
      item.className = 'heat-path';
      addText(item, 'h3', path.label);
      addText(item, 'p', [path.route, path.phase].filter(Boolean)
        .map(id => graph.facets?.find(facet => facet.id === id)?.label || id).join(' · '), 'source');
      const steps = document.createElement('p');
      path.nodes.forEach((id, index) => {
        if (index) steps.append(document.createTextNode(' → '));
        const button = document.createElement('button');
        button.type = 'button';
        button.className = 'path-node';
        button.textContent = label(id);
        button.title = id;
        button.addEventListener('click', () => {
          $('search').value = '';
          segment = '';
          relation = '';
          stage = '';
          select(id);
        });
        steps.append(button);
      });
      item.append(steps);
      addText(item, 'p', path.conditional || '代表性示意；路线条件以来源为准。', 'source');
      if (path.evidence?.length) {
        const refs = document.createElement('p');
        evidenceLinks(refs, path.evidence);
        item.append(refs);
      }
      host.append(item);
    }
  }

  function render() {
    const query = $('search').value.trim().toLocaleLowerCase();
    const matchingEdges = graph.edges.filter(edge => !relation || edge.relation === relation);
    const visible = new Set(graph.nodes.filter(node =>
      (!segment || node.segment === segment) &&
      (!stage || (stage === 'unknown' ? !node.stage : node.stage === stage)) &&
      (!query || node.id.toLocaleLowerCase().includes(query) || node.name.toLocaleLowerCase().includes(query)
        || (nodeCompanyNames.get(node.id) || []).some(name => name.includes(query))) &&
      (!relation || matchingEdges.some(edge => edge.from === node.id || edge.to === node.id))
    ).map(node => node.id));

    companyColumns.forEach(column => {
      column.style.display = visible.has(column.dataset.companiesFor) ? '' : 'none';
    });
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
      const match = (!relation || edge.relation === relation) && visible.has(edge.from) && visible.has(edge.to);
      path.style.display = match ? '' : 'none';
      path.setAttribute('aria-pressed', String(index === selectedEdge));
      path.classList.toggle('facet-hit', Boolean(focusedFacet && edge.facets?.includes(focusedFacet)));
      path.classList.toggle('facet-miss', Boolean(focusedFacet && edge.facets?.length && !edge.facets.includes(focusedFacet)));
    });

    $('empty-state').hidden = visible.size !== 0;
    segmentButtons(); relationButtons(); stageButtons(); facetButtons(); details();
    $('graph-svg').style.width = `${zoom * 100}%`;
    const natural = Number($('graph-svg').dataset.naturalWidth) || 1000;
    $('graph-svg').style.minWidth = `${Math.round(natural * zoom)}px`;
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
  const select = selectNode;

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

  companyColumns.forEach(column => {
    column.style.cursor = 'pointer';
    column.addEventListener('click', () => select(column.dataset.companiesFor));
  });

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
    $('search').value = '';
    segment = '';
    relation = '';
    stage = '';
    focusedFacet = '';
    selected = '';
    selectedEdge = -1;
    zoom = 1;
    updateHash('');
    render();
  });

  window.addEventListener('hashchange', restore);
  window.addEventListener('popstate', restore);
  renderHeatPaths();
  restore();
})();
