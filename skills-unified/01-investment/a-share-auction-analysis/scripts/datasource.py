"""The only module that talks to hithink-finance. One protocol, two sources."""
import datetime as dt
import json
import subprocess
from pathlib import Path

SHANGHAI = dt.timezone(dt.timedelta(hours=8))
CLI = 'hithink-finance'
# Bounds every upstream read so a hung CLI cannot hold the run past its 10s flow
# budget; 5s is already over the 1.5s engine budget and is reported as over-budget.
TIMEOUT = 5

# Auction-stage fields the engine may see. Anything else in the upstream item,
# notably last_price/open_price from the continuous session, is dropped here.
AUCTION_FIELDS = (
    'thscode', 'ticker', 'name', 'auction_price', 'auction_pct', 'auction_volume',
    'auction_amount', 'auction_unmatched', 'auction_turnover_pct',
    'auction_yesterday_ratio_pct', 'auction_volume_ratio', 'pre_close_price',
    'float_market_cap',
)
# Ladder entries carry no prices; only these fields are meaningful to the baseline.
LADDER_FIELDS = ('thscode', 'ticker', 'name', 'board_num', 'seal_nextday', 'sign_level')
# 主要指数（上证 + 科技成长代表 + 中小盘代表）。指数没有集合竞价撮合价，
# `index snapshot` 给的是响应时刻的点位与前收，只能作为参考，不能当竞价成交价。
DEFAULT_INDICES = (('000001.SH', '上证指数'), ('399006.SZ', '创业板指'),
                   ('000905.SH', '中证500'))
# Vendor names differ across domains; map them to contract names at the boundary.
INDEX_RENAMES = {'last_price': 'level', 'prev_price': 'reference_close',
                 'price_change_ratio_pct': 'pct'}
INDEX_FIELDS = ('thscode', 'ticker', 'level', 'reference_close', 'pct')


def sanitize_indices(envelope):
    """index snapshot -> {timestamp, item[]} with contract names and no session fields."""
    data = envelope.get('data') or {}
    items = []
    for item in data.get('item') or []:
        if not isinstance(item, dict):
            continue
        renamed = {INDEX_RENAMES.get(key, key): item.get(key) for key in item}
        items.append({field: renamed[field] for field in INDEX_FIELDS if field in renamed})
    return {'timestamp': data.get('timestamp'), 'item': items}


def sanitize_ladder(envelope):
    """special limit-up-ladder -> {items: [{date, boards{tier: [{...}]}}]}.

    The upstream quote-like fields (price, change) are dropped like the snapshot's,
    because the prior-day baseline is only about board height and sealing.
    """
    days = []
    for day in (envelope.get('data') or {}).get('item') or []:
        boards = day.get('boards') if isinstance(day.get('boards'), dict) else {}
        days.append({
            'date': day.get('date'),
            'boards': {tier: [{field: entry[field] for field in LADDER_FIELDS
                               if field in entry}
                              for entry in entries or [] if isinstance(entry, dict)]
                       for tier, entries in boards.items() if isinstance(tier, str)},
        })
    return {'items': days}


class SourceError(Exception):
    """Upstream data could not be fetched or is not usable."""


class InputError(SourceError):
    """The upstream rejected our arguments (bad thscode, unsupported stage)."""


def sanitize_item(item):
    return {field: item[field] for field in AUCTION_FIELDS if field in item}


def sanitize_snapshot(envelope):
    data = envelope.get('data') or {}
    return {
        # Response assembly moment. Not an observation: the vendor does not state when
        # the quotes were observed, so observed_at stays null unless it is explicit.
        'timestamp': data.get('timestamp'),
        'observed_at': data.get('observed_at'),
        'auction_phase': data.get('auction_phase'),
        'data_status': data.get('data_status'),
        'items': [sanitize_item(item) for item in data.get('item') or []],
    }


class HithinkSource:
    """Shells out to the hithink-finance CLI."""

    def __init__(self, binary=CLI):
        self.binary = binary

    def _call(self, args):
        try:
            result = subprocess.run([self.binary, *args], text=True, capture_output=True,
                                    timeout=TIMEOUT)
        except subprocess.TimeoutExpired as exc:
            raise SourceError(f'hithink-finance {args[0]}: 超过 {TIMEOUT}s 未返回，'
                              f'按上游不可用处理') from exc
        except OSError as exc:
            raise SourceError(f'hithink-finance {args[0]}: 无法执行：{exc}') from exc
        # Failures are written to stderr, successes to stdout.
        for stream in (result.stdout, result.stderr):
            try:
                envelope = json.loads(stream)
            except json.JSONDecodeError:
                continue
            error = envelope.get('error') or {}
            if not envelope.get('ok') and error.get('category') == 'validation':
                raise InputError(f"hithink-finance {args[0]}: "
                                 f"{error.get('code')}: {error.get('message')}")
            if not envelope.get('ok'):
                raise SourceError(f"hithink-finance {args[0]}: "
                                  f"{error.get('code')}: {error.get('message')}")
            return envelope
        detail = (result.stderr or result.stdout or '').strip().splitlines()
        raise SourceError(f'hithink-finance {args[0]}: unreadable response: '
                          f'{detail[-1] if detail else "empty output"}')

    def today(self):
        return dt.datetime.now(SHANGHAI).date()

    def trading_calendar(self):
        envelope = self._call(['market', 'calendar', '--format', 'json'])
        return {item['date'] for item in (envelope.get('data') or {}).get('item') or []}

    def auction_final(self, codes):
        envelope = self._call(['market', 'auction-snapshot', '--thscodes', ','.join(codes),
                               '--stage', 'final', '--format', 'json'])
        return sanitize_snapshot(envelope)

    def auction_benchmark(self, date=None):
        args = ['market', 'auction-benchmark', '--format', 'json']
        if date:
            args.extend(['--date', date])
        return self._call(args).get('data') or {}

    def limit_up_ladder(self):
        return sanitize_ladder(self._call(['special', 'limit-up-ladder', '--format', 'json']))

    def auction_indices(self):
        codes = ','.join(code for code, _ in DEFAULT_INDICES)
        return sanitize_indices(self._call(['index', 'snapshot', '--thscodes', codes,
                                            '--format', 'json']))


class FixtureSource:
    """Replays recorded responses; never touches the network."""

    def __init__(self, directory):
        self.directory = Path(directory)

    def _load(self, name):
        path = self.directory / name
        try:
            return json.loads(path.read_text(encoding='utf-8'))
        except (OSError, json.JSONDecodeError) as exc:
            raise SourceError(f'fixture {path}: {exc}') from exc

    def today(self):
        # A recorded run is replayed as the day it was recorded.
        snapshot = sanitize_snapshot(self._load('auction-snapshot.json'))
        return dt.datetime.fromtimestamp(snapshot['timestamp'] / 1000, SHANGHAI).date()

    def trading_calendar(self):
        envelope = self._load('calendar.json')
        return {item['date'] for item in (envelope.get('data') or {}).get('item') or []}

    def auction_final(self, codes):
        snapshot = sanitize_snapshot(self._load('auction-snapshot.json'))
        # Replay only what was asked for, like the upstream does.
        snapshot['items'] = [item for item in snapshot['items']
                             if item.get('thscode') in codes]
        return snapshot

    def auction_benchmark(self, date=None):
        return self._load('auction-benchmark.json').get('data') or {}

    def limit_up_ladder(self):
        # No recorded ladder is a gap, not a zero baseline.
        return sanitize_ladder(self._load('limit-up-ladder.json'))

    def auction_indices(self):
        # A recording without the optional index leg is a gap, never a zero.
        return sanitize_indices(self._load('index-snapshot.json'))
