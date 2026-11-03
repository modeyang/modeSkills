(() => {
  const visible = () => [...document.querySelectorAll('[data-node]')].filter(node => getComputedStyle(node).display !== 'none');
  const check = (condition, message) => { if (!condition) throw Error(message); };
  try {
    check(visible().length === 3, 'edge-free graph keeps nodes');
    document.querySelector('#segment-filters [data-value="sense"]').click();
    check(visible().length === 2, 'segment filter works without edges');
    document.querySelector('.path-node').click();
    check(visible().length === 3 && document.querySelector('[data-node="demo.sense.vision"]').getAttribute('aria-pressed') === 'true', 'heat path reveals node without edges');
    document.body.dataset.testResult = 'PASS';
  } catch (error) { document.body.dataset.testResult = 'FAIL: ' + error.message; }
})();
