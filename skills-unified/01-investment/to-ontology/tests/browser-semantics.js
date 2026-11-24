(async () => {
  const errors = window.testErrors;
  const check = (condition, message) => { if (!condition) throw Error(message); };
  const $ = id => document.getElementById(id);
  try {
    const initialDetails = $('details').textContent;
    check(initialDetails.includes('指向此节点的关系'), 'incoming relation heading');
    check(initialDetails.includes('从此节点出发的关系'), 'outgoing relation heading');
    check(initialDetails.includes('前者的产出是后者的输入'), 'feeds semantic');
    check(initialDetails.includes('前者在实现中消费后者'), 'uses semantic');
    check(initialDetails.includes('低置信度'), 'low confidence label');
    check(!initialDetails.includes('上游') && !initialDetails.includes('下游'), 'no upstream/downstream labels');
    const directScope = document.querySelector('#purity-scope-toggle [data-scope="direct"]');
    const withAdjScope = document.querySelector('#purity-scope-toggle [data-scope="with_adjacent"]');
    check(directScope && directScope.getAttribute('aria-pressed') === 'true', 'defaults to direct-only scope');
    check(initialDetails.includes('暂无直接业务公司映射'), 'direct-only gap shown for adjacent-only node');
    withAdjScope.click();
    const details = $('details').textContent;
    check(details.includes('未核验'), 'unverified shown in Chinese');
    check(!details.includes('unverified'), 'raw status hidden from body text');
    const status = document.querySelector('#details .badge.verify.unverified');
    check(status && status.textContent === '未核验', 'unverified badge');
    const low = document.querySelector('path.edge.confidence-low');
    const medium = document.querySelector('path.edge.confidence-medium');
    check(low, 'low edge present');
    check(getComputedStyle(low).strokeDasharray !== 'none', 'low edge dashed');
    check(medium && getComputedStyle(medium).strokeDasharray === 'none', 'medium edge solid');
    check(document.querySelector('[data-confidence="low"]'), 'confidence exposed on edge');
    check(document.querySelector('.legend').textContent.includes('虚线为低置信度'), 'legend');
    const relationButtons = [...document.querySelectorAll('#relation-filters button')].map(button => button.textContent);
    check(relationButtons.includes('前者的产出是后者的输入'), 'relation filter uses Chinese semantics');
    check(!relationButtons.includes('feeds'), 'relation filter hides vocabulary ids');
    check(document.documentElement.scrollWidth <= innerWidth, '390px horizontal overflow');
    check(errors.length === 0, 'script errors: ' + errors.join(', '));
    document.body.dataset.testResult = 'PASS';
  } catch (error) { document.body.dataset.testResult = 'FAIL: ' + error.message; }
})();
