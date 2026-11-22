(async () => {
  const errors = window.testErrors;
  const check = (condition, message) => { if (!condition) throw Error(message); };
  const $ = id => document.getElementById(id);
  const tierRows = tier => [...document.querySelectorAll(`[data-purity-tier="${tier}"] tbody tr`)].map(tr => tr.dataset.companyId);
  const wait = () => new Promise(resolve => setTimeout(resolve, 60));
  try {
    check(location.hash === '#node=demo.sense.vision', 'initial hash for vision node');

    // 1. Verify Tier 1 -> Tier 2 -> Tier 3 grouping order
    const tierSections = [...document.querySelectorAll('#details [data-purity-tier]')].map(el => el.dataset.purityTier);
    check(
      tierSections.join(',') === 'tier_1_verified_quantified,tier_2_unverified_estimated,tier_3_unquantified_or_disputed',
      'tier section order: ' + tierSections.join(','),
    );

    // 2. Verify all 11 required matrix headers
    const headers = [...document.querySelectorAll('[data-purity-tier="tier_1_verified_quantified"] thead th')].map(th => th.textContent.trim());
    const expectedHeaders = [
      '公司与代码', '市场', '角色', '核验状态', '营收暴露%', '利润贡献%',
      '供应层级', '商业化阶段', '全球对齐', '大客户锚点', '证据链接',
    ];
    check(headers.join('|') === expectedHeaders.join('|'), 'table headers: ' + headers.join('|'));

    // 3. Verify initial (with_adjacent) ordering, intervals preserved, and all columns populated
    check(tierRows('tier_1_verified_quantified').join(',') === 'co-t1-adj,co-t1-top,co-t1-mid', 't1 with_adjacent rows: ' + tierRows('tier_1_verified_quantified').join(','));
    check(tierRows('tier_2_unverified_estimated').join(',') === 'co-t2-est', 't2 rows: ' + tierRows('tier_2_unverified_estimated').join(','));
    check(tierRows('tier_3_unquantified_or_disputed').join(',') === 'co-t3-a,co-t3-z', 't3 rows: ' + tierRows('tier_3_unquantified_or_disputed').join(','));

    const detailsText = $('details').textContent;
    for (const expected of [
      '龙头核验科技 (600001.SH)', 'CN-A', 'US', 'HK', 'PRIVATE',
      '直接业务', '相邻业务', '已核验', '未核验', '有争议',
      '40–60%', '30–50%', '20–40%', '约 60–80%（估算）', '约 10–20%（估算）',
      '一供', '二供', '代工', '在售', '试产', '验证', '研发',
      '切入海外龙头供应链', '对标国产替代', '大客户甲、大客户乙', '海外锚点',
      '未参与纯度排序',
    ]) {
      check(detailsText.includes(expected), 'missing expected matrix text: ' + expected);
    }
    check(!detailsText.includes('unverified'), 'raw unverified must stay hidden from body text');
    check(document.querySelectorAll('#details .table-wrap table.purity-table').length === 3, '3 purity tables');
    check(document.querySelectorAll('#details table.purity-table a[href]').length === 6, '6 evidence links across rows');

    // 4. Toggle to "仅看直接业务" and verify adjacent company disappears immediately
    const scopeBtn = scope => document.querySelector(`#purity-scope-toggle [data-scope="${scope}"]`);
    check(scopeBtn('direct') && scopeBtn('with_adjacent'), 'scope toggle buttons exist');
    check(scopeBtn('with_adjacent').getAttribute('aria-pressed') === 'true' && scopeBtn('direct').getAttribute('aria-pressed') === 'false', 'initial scope toggle state');

    scopeBtn('direct').click();
    check(scopeBtn('direct').getAttribute('aria-pressed') === 'true' && scopeBtn('with_adjacent').getAttribute('aria-pressed') === 'false', 'direct scope active');
    check(tierRows('tier_1_verified_quantified').join(',') === 'co-t1-top,co-t1-mid', 't1 direct_only rows: ' + tierRows('tier_1_verified_quantified').join(','));
    check(!$('details').textContent.includes('相邻龙头港股'), 'adjacent company removed in direct-only mode');

    // Toggle back to "含相邻业务"
    scopeBtn('with_adjacent').click();
    check(scopeBtn('with_adjacent').getAttribute('aria-pressed') === 'true' && scopeBtn('direct').getAttribute('aria-pressed') === 'false', 'with_adjacent scope active');
    check(tierRows('tier_1_verified_quantified').join(',') === 'co-t1-adj,co-t1-top,co-t1-mid', 'adjacent company restored');

    // 5. Select node with ONLY an unquantified adjacent company (demo.compute.controller)
    document.querySelector('[data-node="demo.compute.controller"]').dispatchEvent(new MouseEvent('click', {bubbles: true}));
    await wait();
    check($('details').textContent.includes('暂无已量化的营收暴露数据'), 'unquantified gap notice shown');
    check(tierRows('tier_3_unquantified_or_disputed').join(',') === 'co-t1-adj', 'adjacent unquantified lands in tier 3');

    // Switch to direct-only on adjacent-only node -> explicit direct-business gap notice
    document.querySelector('#purity-scope-toggle [data-scope="direct"]').click();
    check($('details').textContent.includes('暂无直接业务公司映射') && $('details').textContent.includes('相邻业务'), 'direct-only gap notice mentions adjacent');
    check(document.querySelectorAll('#details table.purity-table').length === 0, 'no fabricated table when direct-only is empty');

    // 6. Select unmapped node (demo.act.motion) -> coverage gap
    document.querySelector('[data-node="demo.act.motion"]').dispatchEvent(new MouseEvent('click', {bubbles: true}));
    await wait();
    check($('details').textContent.includes('公司覆盖缺口') && $('details').textContent.includes('暂无公司业务映射'), 'unmapped node gap notice');

    // 7. Narrow viewport (390px) overflow check and zero script errors
    document.querySelector('[data-node="demo.sense.vision"]').dispatchEvent(new MouseEvent('click', {bubbles: true}));
    await wait();
    check(innerWidth === 390, 'viewport width: ' + innerWidth);
    check(document.documentElement.scrollWidth <= innerWidth, '390px horizontal overflow: ' + document.documentElement.scrollWidth + ' > ' + innerWidth);
    check(errors.length === 0, 'script errors: ' + errors.join(', '));
    document.body.dataset.testResult = 'PASS';
  } catch (error) {
    document.body.dataset.testResult = 'FAIL: ' + error.message;
  }
})();
