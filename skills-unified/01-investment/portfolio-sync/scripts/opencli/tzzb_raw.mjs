// Read-only tzzb endpoints. Response text stays unparsed across the browser bridge.
const paths = {
  accounts: '/caishen_fund/pc/account/v1/account_list',
  positions: '/caishen_fund/pc/asset/v1/stock_position',
  trades: '/caishen_fund/pc/account/v2/get_money_history',
};

export async function read(page, {kind, account = 0, page: pageNumber = 1}) {
  if (!Object.hasOwn(paths, kind) || !Number.isInteger(account) || account < 0 ||
      !Number.isInteger(pageNumber) || pageNumber < 1 || pageNumber > 1000) throw Error('invalid arguments');
  await page.goto('https://tzzb.10jqka.com.cn/robots.txt');
  return page.evaluate(`(async () => {
    const paths = ${JSON.stringify(paths)};
    const kind = ${JSON.stringify(kind)}, index = ${account}, page = ${pageNumber};
    const prefix = 'https://tzzb.10jqka.com.cn/caishen_httpserver/tzzb';
    const cookie = document.cookie.split('; ').find(x => x.startsWith('userid='));
    const userid = cookie ? decodeURIComponent(cookie.slice(7)) : '';
    async function request(path, params) {
      const form = new URLSearchParams({terminal:'1', version:'0.0.0', ...params});
      if (userid) { form.set('userid', userid); form.set('user_id', userid); }
      const response = await fetch(prefix + path, {method:'POST', credentials:'include',
        headers:{'content-type':'application/x-www-form-urlencoded;charset=UTF-8'}, body:form});
      return {status:response.status, body:await response.text()};
    }
    if (kind === 'accounts') return request(paths.accounts, {});
    const accounts = await request(paths.accounts, {});
    if (accounts.status !== 200) throw Error('account request failed');
    const root = JSON.parse(accounts.body);
    if (String(root.error_code ?? root.code) !== '0' || !root.ex_data) throw Error('account response invalid');
    const data = root.ex_data, rows = [];
    for (const type of ['manual','common','rzrq','fund']) {
      if (!Array.isArray(data[type])) throw Error('account list incomplete');
      for (const item of data[type]) rows.push({type, item});
    }
    const selected = rows[index];
    if (!selected) throw Error('account unavailable');
    const item = selected.item, type = selected.type;
    const fields = ['manual_id','manualid','fund_key','fundid','custid'];
    for (const k of fields) {
      const value = item[k];
      if (value == null) continue;
      if (typeof value === 'number' && Number.isSafeInteger(value) && value >= 0) item[k] = String(value);
      else if (typeof value !== 'string' || !/^[A-Za-z0-9_.-]+$/.test(value)) throw Error('unsafe account identifier');
    }
    const params = {manual_id:item.manual_id || item.manualid || '',
      fund_key:type === 'common' ? item.fund_key || '' : '',
      rzrq_fund_key:type === 'rzrq' ? item.fund_key || '' : '',
      fundid:type === 'fund' ? item.fundid || '' : '', custid:type === 'rzrq' ? item.custid || '' : ''};
    if (kind === 'positions') params.is_merge = '0';
    else Object.assign(params, {start_date:'', end_date:'', page:String(page), count:'200', sort_type:'', sort_order:'', h5id:''});
    return request(paths[kind], params);
  })()`);
}
