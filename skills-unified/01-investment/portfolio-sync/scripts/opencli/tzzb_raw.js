import { cli, Strategy } from '@jackwener/opencli/registry';
import { read } from './tzzb_raw.mjs';

cli({
  site: 'tzzb-raw', name: 'read', access: 'read', browser: true,
  domain: 'tzzb.10jqka.com.cn', strategy: Strategy.COOKIE,
  description: 'Read original ledger response for a private collector',
  args: [
    {name: 'kind', type: 'str', required: true, choices: ['accounts', 'positions', 'trades']},
    {name: 'account', type: 'int', default: 0},
    {name: 'page', type: 'int', default: 1},
  ],
  func: (page, args) => read(page, args),
});
