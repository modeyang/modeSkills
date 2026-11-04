(() => {
  const graph = JSON.parse(document.getElementById('GRAPH_DATA').textContent);
  const $ = id => document.getElementById(id);
  const nodes = new Map(graph.nodes.map(node => [node.id, node]));
  const cards = [...document.querySelectorAll('[data-node]')];
  const companyColumns = [...document.querySelectorAll('[data-companies-for]')];
  const paths = [...document.querySelectorAll('[data-edge]')];
  // Searching a company name should surface the nodes it maps to.
  const nodeCompanyNames = new Map();
  graph.companies.forEach(company => company.exposures.forEach(exposure => {
    const names = nodeCompanyNames.get(exposure.node) || [];
    names.push(company.name.toLocaleLowerCase(), (company.ticker || '').toLocaleLowerCase());
    nodeCompanyNames.set(exposure.node, names);
  }));
  let segment = '', relation = '', stage = '', selected = '', zoom = 1;
  const label = id => nodes.get(id)?.name || id;
  // Confidence is a claim about the relation, never a verification result.
  const confidenceLabels = {high: '高置信度', medium: '中置信度', low: '低置信度'};
  const verificationLabels = {verified: '已核验', unverified: '未核验', disputed: '有争议', outdated: '已过期'};
  const confidenceLabel = value => graph.confidenceLabels?.[value] || confidenceLabels[value] || value;
  const relationText = value => graph.relations?.[value] || value;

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
  const relationButtons = filters($('relation-filters'), [...new Set(graph.edges.map(edge => edge.relation))].map(id => ({id, label: relationText(id)})), () => relation, value => relation = value);
  // Undeclared stages are a real category: they appear as 未知 and stay visible by default.
  const stageItems = [...new Set(graph.nodes.map(node => node.stage).filter(Boolean))]
    .map(id => ({id, label: graph.stageLabels?.[id] || id}));
  if (graph.nodes.some(node => !node.stage)) stageItems.push({id: 'unknown', label: '阶段未知'});
  const stageButtons = filters($('stage-filters'), stageItems, () => stage, value => stage = value);

  function details() {
    const panel = $('details');
    panel.replaceChildren();
    const node = nodes.get(selected);
    if (!node) { panel.textContent = '选择节点查看详情。'; return; }
    const title = document.createElement('h2');
    title.textContent = node.name;
    panel.append(title);
    const add = (name, value) => {
      const p = document.createElement('p');
      const strong = document.createElement('strong');
      strong.textContent = name + '：';
      p.append(strong, document.createTextNode(value || '无'));
      panel.append(p);
    };
    add('节点 ID', node.id);
    add('定义', node.summary);
    const incoming = graph.edges.filter(edge => edge.to === node.id);
    const outgoing = graph.edges.filter(edge => edge.from === node.id);
    if (!incoming.length && !outgoing.length) add('关系', '暂无已登记关系');
    addRelations(panel, '指向此节点的关系', incoming);
    addRelations(panel, '从此节点出发的关系', outgoing);
    add('卡点', node.bottleneck);
    add('Facet', node.facets.map(id => graph.facets.find(facet => facet.id === id)?.label || id).join('、'));
    add('生命周期阶段', node.stage ? (graph.stageLabels?.[node.stage] || node.stage) : '未知（未填写）');
    add('全球锚点', node.global_benchmark || '未知（未填写）');
    const exposures = graph.companies.flatMap(company => company.exposures.filter(exposure => exposure.node === node.id).map(exposure => ({company, exposure})));
    if (!exposures.length) { add('公司覆盖缺口', '暂无公司业务映射'); return; }
    const heading = document.createElement('h3'); heading.textContent = '公司业务'; panel.append(heading);
    exposures.forEach(({company, exposure}) => {
      const p = document.createElement('p');
      const badge = document.createElement('span');
      badge.className = `badge ${exposure.role}`;
      badge.textContent = exposure.role === 'direct' ? '直接业务' : '相邻业务';
      const status = document.createElement('span');
      status.className = `badge verify ${exposure.verification_status}`;
      status.textContent = verificationLabels[exposure.verification_status] || exposure.verification_status;
      status.title = exposure.verification_status;
      p.append(badge, status, document.createTextNode(` ${company.name} (${company.ticker}) · ${exposure.business_id} · ${exposure.as_of} `));
      if (exposure.global_alignment) {
        const alignment = document.createElement('span');
        alignment.className = 'badge alignment';
        alignment.textContent = `全球对齐：${graph.alignmentLabels?.[exposure.global_alignment] || exposure.global_alignment} `;
        p.append(alignment);
      }
      exposure.evidence.forEach((path, i) => {
        const link = document.createElement('a'); link.href = path; link.textContent = `证据 ${i + 1}`; p.append(link, ' ');
      });
      panel.append(p);
    });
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
      card.hidden = !visible.has(card.dataset.node);
      card.style.display = card.hidden ? 'none' : '';
      card.setAttribute('aria-pressed', String(card.dataset.node === selected));
    });
    paths.forEach((path, i) => { const edge = graph.edges[i]; path.style.display = matchingEdges.includes(edge) && visible.has(edge.from) && visible.has(edge.to) ? '' : 'none'; });
    $('empty-state').hidden = visible.size !== 0;
    segmentButtons(); relationButtons(); stageButtons(); details();
    $('graph-svg').style.width = `${zoom * 100}%`;
    // Render at natural size so the company column stays legible; the container scrolls instead.
    const natural = Number($('graph-svg').dataset.naturalWidth) || 1000;
    $('graph-svg').style.minWidth = `${Math.round(natural * zoom)}px`;
  }
  function select(id) {
    selected = nodes.has(id) ? id : '';
    const hash = selected ? `#node=${encodeURIComponent(selected)}` : '';
    if (location.hash !== hash) {
      if (hash) location.hash = hash;
      else history.pushState(null, '', location.pathname + location.search);
    }
    render();
  }
  function restore() {
    const id = new URLSearchParams(location.hash.slice(1)).get('node');
    selected = nodes.has(id) ? id : '';
    render();
  }
  // Clicking a company column opens the node, where the full list and evidence live.
  companyColumns.forEach(column => {
    column.style.cursor = 'pointer';
    column.addEventListener('click', () => select(column.dataset.companiesFor));
  });
  cards.forEach(card => {
    card.addEventListener('click', () => select(card.dataset.node));
    card.addEventListener('keydown', event => {
      if (event.key === 'Enter' || event.key === ' ') { event.preventDefault(); select(card.dataset.node); }
    });
  });
  $('search').addEventListener('input', render);
  $('zoom-in').addEventListener('click', () => { zoom = Math.min(2, zoom + 0.25); render(); });
  $('zoom-out').addEventListener('click', () => { zoom = Math.max(0.5, zoom - 0.25); render(); });
  $('reset').addEventListener('click', () => { $('search').value = ''; segment = ''; relation = ''; stage = ''; zoom = 1; select(''); });
  window.addEventListener('hashchange', restore);
  window.addEventListener('popstate', restore);
  restore();
})();
