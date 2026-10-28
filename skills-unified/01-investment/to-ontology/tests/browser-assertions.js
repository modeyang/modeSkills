(async () => {
  const errors = window.testErrors;
  const check = (condition, message) => { if (!condition) throw Error(message); };
  const $ = id => document.getElementById(id);
  const visible = () => [...document.querySelectorAll('[data-node]')].filter(n => getComputedStyle(n).display !== 'none');
  const clickFilter = (id, value) => [...$(id).children].find(button => button.dataset.value === value).click();
  const wait = () => new Promise(resolve => setTimeout(resolve, 80));
  try {
    check(location.hash === '#node=demo.sense.vision', 'initial hash');
    check($('details').textContent.includes('合成的视觉输入'), 'initial details');
    check($('details').textContent.includes('示例感知科技') && $('details').textContent.includes('示例系统公司'), 'companies');
    check($('details').querySelector('.direct') && $('details').querySelector('.adjacent') && $('details').querySelectorAll('a[href]').length === 2, 'badges and evidence');
    $('search').value = 'CONTROLLER'; $('search').dispatchEvent(new Event('input'));
    clickFilter('segment-filters', 'compute'); clickFilter('relation-filters', 'feeds');
    check(visible().length === 1 && visible()[0].dataset.node === 'demo.compute.controller', 'combined filters and ID search');
    $('search').value = '视觉'; $('search').dispatchEvent(new Event('input'));
    check(visible().length === 0 && !$('empty-state').hidden, 'empty state');
    $('reset').click(); $('reset').click();
    check(visible().length === 3 && !$('search').value && !location.hash && $('details').textContent.includes('选择节点'), 'repeated reset');
    await wait();
    const node = document.querySelector('[data-node="demo.compute.controller"]');
    node.dispatchEvent(new KeyboardEvent('keydown', {key: ' ', bubbles: true}));
    check(location.hash.includes('demo.compute.controller') && $('details').textContent.includes('响应延迟') && $('details').textContent.includes('视觉感知') && $('details').textContent.includes('运动执行') && $('details').textContent.includes('硬件'), 'keyboard details');
    await wait();
    document.querySelector('[data-node="demo.act.motion"]').dispatchEvent(new KeyboardEvent('keydown', {key: 'Enter', bubbles: true}));
    check($('details').textContent.includes('控制精度') && $('details').textContent.includes('公司覆盖缺口'), 'enter selection and coverage gap');
    await wait();
    history.back(); await wait();
    check($('details').textContent.includes('响应延迟'), 'back restores');
    history.forward(); await wait();
    check($('details').textContent.includes('控制精度'), 'forward restores');
    $('zoom-in').click(); check($('graph-svg').style.width === '125%', 'zoom');
    $('reset').click(); check($('graph-svg').style.width === '100%', 'zoom reset');
    check(innerWidth === 390, 'viewport width: ' + innerWidth);
    check(document.documentElement.scrollWidth <= innerWidth, '390px horizontal overflow');
    check(errors.length === 0, 'script errors: ' + errors.join(', '));
    document.body.dataset.testResult = 'PASS';
  } catch (error) { document.body.dataset.testResult = 'FAIL: ' + error.message; }
})();
